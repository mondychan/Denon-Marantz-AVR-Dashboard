"""Denon Dashboard — FastAPI backend."""
from __future__ import annotations

import asyncio
import access
import json
import logging
import os
import re
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response, JSONResponse

from config import settings
from denon.const import COMMAND_PATTERN
from denon.discovery import discover_receivers
from routes import power, volume, audio, zone2, media, status, androidtv
from state import app_state

# ---- Logging ----
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
_LOGGER = logging.getLogger("denon_dashboard")

# Compiled command regex from shared constant
_COMMAND_RE = re.compile(COMMAND_PATTERN)

# ---- WebSocket limits ----
MAX_WS_CLIENTS = 20
WS_MSG_RATE_LIMIT = 10  # max messages per second per client


# ---- Background discovery ----

async def _auto_discover_and_connect() -> None:
    """Background task: discover receiver and connect. Retries every 30s until found."""
    _LOGGER.info("No DENON_DASHBOARD_DENON_HOST set — starting auto-discovery in background...")
    while True:
        app_state.discovering = True
        await app_state.broadcast_state()
        try:
            devices = await discover_receivers(timeout=5.0)
            if len(devices) > 1:
                _LOGGER.warning("Multiple receivers detected. Select a receiver explicitly.")
                app_state.discovering = False
                await app_state.broadcast_state()
                return
            if devices:
                if app_state.telnet:
                    app_state.discovering = False
                    return
                host = devices[0]["ip"]
                _LOGGER.info("Auto-discovered receiver at %s (%s)", host, devices[0].get("model"))
                app_state.discovering = False
                await app_state.connect_to_host(host)
                return  # success — stop retrying
            else:
                _LOGGER.warning("Auto-discovery found no receivers — retrying in 30s")
        except Exception as exc:
            _LOGGER.error("Auto-discovery error: %s — retrying in 30s", exc)
        app_state.discovering = False
        await app_state.broadcast_state()
        await asyncio.sleep(30)


async def _monitor_tv(host, saved):
    tv, adb = app_state.android_tv, app_state.android_adb
    if host:
        tv.host = host
    if saved and (not host or saved[0] == host):
        adb.host, adb.port = saved
    elif host and adb.enabled:
        adb.host = host
    await asyncio.gather(_watch_remote(tv), _watch_adb(adb))


async def _watch_remote(tv):
    delay = 1
    while True:
        try:
            if tv.host and not tv.connected and not tv.paired and not tv.pairing and tv.error != "Pairing required":
                await asyncio.wait_for(tv.connect(tv.host), 12)
        except Exception as exc:
            _LOGGER.warning("TV unavailable: %s", type(exc).__name__)
        delay = min(30, delay * 2)
        await asyncio.sleep(min(10, delay) if app_state.ws_clients else delay)


async def _watch_adb(adb):
    delay = 1
    while True:
        try:
            if adb.enabled and adb.host:
                previous = adb._observed
                observed = await adb._get_state()
                if previous != observed:
                    await app_state.broadcast_state()
                if observed not in ("device", "unauthorized") and not adb._lock.locked():
                    await adb.connect(adb.host, adb.port)
                    await app_state.broadcast_state()
        except Exception as exc:
            _LOGGER.debug("ADB unavailable: %s", type(exc).__name__)
        delay = min(30, delay * 2)
        await asyncio.sleep(min(10, delay) if app_state.ws_clients else delay)


async def _start_receiver(host):
    if host:
        await app_state.connect_to_host(host)
    else:
        await _auto_discover_and_connect()
    if settings.preload_radio:
        await media.preload_radio_stations()


@asynccontextmanager
async def lifespan(app: FastAPI):
    from preferences import load_preferences
    prefs = load_preferences()
    app_state.theme_config = prefs.get("theme", {"base": "gold", "overrides": {}})

    # Build source name cache from env config
    app_state.source_name_cache = settings.source_name_map.copy()
    _LOGGER.info(
        "Configured %d custom source names: %s",
        len(app_state.source_name_cache),
        list(app_state.source_name_cache.keys()),
    )

    # Track background tasks for graceful shutdown
    bg_task: asyncio.Task | None = None
    adb_task: asyncio.Task | None = None

    host = settings.denon_host
    if settings.demo_mode:
        _LOGGER.info("Demo mode enabled — using mock receiver (no real AVR needed)")
        await app_state.start_demo()
    else:
        bg_task = asyncio.create_task(_start_receiver(host))
    if not settings.demo_mode:
        adb_task = asyncio.create_task(_monitor_tv(
            settings.android_tv_host or app_state.android_tv.load_last_host(),
            app_state.android_adb.load_last_host(),
        ))

    yield

    # Graceful shutdown: cancel background tasks
    if bg_task and not bg_task.done():
        bg_task.cancel()
        try:
            await bg_task
        except asyncio.CancelledError:
            pass
    if adb_task and not adb_task.done():
        adb_task.cancel()
        try:
            await adb_task
        except asyncio.CancelledError:
            pass
    if app_state.sleep_timer:
        app_state.sleep_timer.cancel()
    pending_adb = getattr(app_state.android_adb, "_reconnect_task", None)
    if pending_adb:
        pending_adb.cancel()
        await asyncio.gather(pending_adb, return_exceptions=True)
    if app_state._calibration_task:
        app_state._calibration_task.cancel()
        await asyncio.gather(app_state._calibration_task, return_exceptions=True)
    if app_state._media_poll_task:
        app_state._media_poll_task.cancel()
        await asyncio.gather(app_state._media_poll_task, return_exceptions=True)
    if app_state.heos:
        await app_state.heos.disconnect()
    if app_state.telnet:
        await app_state.telnet.disconnect()
    await app_state.android_tv.disconnect()
    await app_state.android_adb.disconnect()


# ---- App ----

app = FastAPI(
    title="Denon Dashboard API",
    version="2.0.0",
    description="Control API for Denon AVR receivers (telnet-only)",
    lifespan=lifespan,
)

# Security headers
def trusted_origin(origin: str, host: str, secure: bool) -> bool:
    # HTTPS proxies can terminate TLS before the private HTTP hop.
    return (not origin or origin in cors_origins or origin == f"https://{host}"
            or (not secure and origin == f"http://{host}"))


class _SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.method != "OPTIONS":
            origin = request.headers.get("origin")
            if request.url.path.startswith("/api/") and not trusted_origin(origin, request.headers.get("host", ""), request.url.scheme == "https"):
                return JSONResponse({"detail": "Origin rejected"}, status_code=403)
            if not access.allowed(request):
                return JSONResponse({"detail": "Sign in as administrator"}, status_code=403)
            expected = request.headers.get("x-device")
            if expected:
                actual = (app_state.android_adb.host if request.url.path.startswith("/api/v1/androidtv/adb")
                          else getattr(app_state.telnet, "host", None))
                if expected != actual:
                    return JSONResponse({"detail": "Device changed. Refresh first."}, status_code=409)
        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=(), payment=()"
        )
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "img-src 'self' blob: data: http: https:; "
            "style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; "
            "connect-src 'self' ws: wss:; "
            "frame-ancestors 'none'"
        )
        return response

app.add_middleware(_SecurityHeadersMiddleware)

# CORS — configurable via DENON_DASHBOARD_CORS_ORIGINS (empty = same-origin only)
cors_origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
if cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-Device"],
    )

# ---- Include routers ----
app.include_router(access.router)
app.include_router(power.router)
app.include_router(volume.router)
app.include_router(audio.router)
app.include_router(zone2.router)
app.include_router(media.router)
app.include_router(status.router)
app.include_router(androidtv.router)


# ---- WebSocket ----

@app.websocket("/api/v1/ws")
async def websocket_endpoint(ws: WebSocket):
    # Validate Origin to prevent Cross-Site WebSocket Hijacking (CSWSH)
    origin = ws.headers.get("origin", "")
    if origin:
        allowed = trusted_origin(origin, ws.headers.get("host", ""), ws.url.scheme == "wss")
        if not allowed and origin:  # allow empty origin (non-browser clients)
            _LOGGER.warning("Rejected WebSocket origin %r (host %r)", origin[:150], ws.headers.get("host"))
            await ws.close(code=4003, reason="Origin not allowed")
            return

    # Enforce max client cap
    if len(app_state.ws_clients) >= MAX_WS_CLIENTS:
        await ws.close(code=4008, reason="Too many clients")
        return

    if not access.role(ws):
        await ws.close(code=4003)
        return
    await ws.accept()
    queue = asyncio.Queue(maxsize=1)
    app_state.ws_clients[ws] = queue
    pump = asyncio.create_task(app_state.stream(ws, queue))

    async def report(error):
        await asyncio.wait_for(ws.send_json({"event": "command", "error": error}), 2)

    _LOGGER.info("WebSocket client connected (%d total)", len(app_state.ws_clients))
    try:
        # Send current state immediately
        queue.put_nowait(json.dumps(app_state.build_status()))

        # Per-client rate limiting state
        msg_times: list[float] = []

        # Keep alive and handle incoming commands
        while True:
            data = await ws.receive_text()
            if not access.role(ws):
                await ws.close(code=4003)
                break

            # Rate limit: max WS_MSG_RATE_LIMIT messages per second
            now = time.monotonic()
            msg_times = [t for t in msg_times if now - t < 1.0]
            if len(msg_times) >= WS_MSG_RATE_LIMIT:
                await report("Too many commands")
                continue
            msg_times.append(now)

            try:
                msg = json.loads(data)
                if not isinstance(msg, dict):
                    continue
                if msg.get("target") and msg["target"] != getattr(app_state.telnet, "host", None):
                    await report("Receiver changed")
                    continue
                cmd = msg.get("command")
                if access.role(ws) == "control" and (not isinstance(cmd, str) or not re.fullmatch(r"(?:MV|MU|Z2|ZM|PW|SI|MS|CV|PS|SLP|ECO)[A-Z0-9 :?.+/\-]{1,45}", cmd)):
                    continue
                if cmd and app_state.telnet:
                    if isinstance(cmd, str) and _COMMAND_RE.fullmatch(cmd):
                        if not await app_state.telnet.send(cmd):
                            await report("Command rejected or receiver offline")
            except json.JSONDecodeError:
                pass
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        _LOGGER.debug("WebSocket error: %s", exc)
    finally:
        app_state.ws_clients.pop(ws, None)
        pump.cancel()
        await asyncio.gather(pump, return_exceptions=True)
        _LOGGER.info(
            "WebSocket client disconnected (%d remaining)", len(app_state.ws_clients)
        )


# ---- Static files (served last, catches all non-API routes) ----

_STATIC_DIR = os.environ.get("STATIC_DIR", "/app/static")
if os.path.isdir(_STATIC_DIR):
    app.mount("/", StaticFiles(directory=_STATIC_DIR, html=True), name="static")
