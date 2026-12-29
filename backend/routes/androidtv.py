"""Android TV Remote protocol endpoints."""
from __future__ import annotations

import ipaddress
import asyncio
import logging
import re
import time
import uuid
import shlex
import telemetry
from urllib.parse import urlsplit
from fastapi.responses import StreamingResponse
from typing import Literal

from androidtvremote2 import CannotConnect, ConnectionClosed, InvalidAuth
from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field

from androidtv.diagnostics import guidance, package_state
from androidtv.discovery import discover_android_tvs
import access
from fastapi import Depends, Request
from androidtv.registry import registry, selected as app_state, select_profile

_LOGGER = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/androidtv", tags=["androidtv"], dependencies=[Depends(select_profile)])

AndroidTvKey = Literal[
    "SEARCH", "GUIDE", "INFO", "SETTINGS", "APP_SWITCH", "CAPTIONS",
    "MEDIA_FAST_FORWARD", "MEDIA_REWIND", "DEL", "ENTER",
    "0","1","2","3","4","5","6","7","8","9",
    "DPAD_UP",
    "DPAD_DOWN",
    "DPAD_LEFT",
    "DPAD_RIGHT",
    "DPAD_CENTER",
    "BACK",
    "HOME",
    "MENU",
    "POWER",
    "SLEEP",
    "MEDIA_PLAY_PAUSE",
    "MEDIA_PLAY",
    "MEDIA_PAUSE",
    "MEDIA_STOP",
    "MEDIA_NEXT",
    "MEDIA_PREVIOUS",
    "VOLUME_UP",
    "VOLUME_DOWN",
    "VOLUME_MUTE",
    "MUTE",
    "CHANNEL_UP",
    "CHANNEL_DOWN",
]


class AndroidTvHostRequest(BaseModel):
    host: str = Field(..., min_length=2, max_length=80)


class AndroidTvPairFinishRequest(BaseModel):
    code: str = Field(..., min_length=4, max_length=32, pattern=r"^\s*[A-Za-z0-9]{4,12}\s*$")


class Target(BaseModel):
    target: str | None = Field(None, max_length=80)
    mode: Literal["auto", "remote", "adb"] = "remote"


class AndroidTvKeyRequest(Target):
    key: AndroidTvKey


class AndroidTvTextRequest(Target):
    text: str = Field(..., min_length=1, max_length=500, pattern=r"^[^\r\n]+$")


class AndroidTvAdbConnectRequest(BaseModel):
    host: str = Field(..., min_length=2, max_length=80)
    port: int = Field(5555, ge=1, le=65535)


class AndroidTvAdbPairRequest(BaseModel):
    host: str = Field(..., min_length=2, max_length=80)
    port: int = Field(..., ge=1, le=65535)
    code: str = Field(..., min_length=4, max_length=32, pattern=r"^\s*[A-Za-z0-9]{4,12}\s*$")


class AndroidTvAdbAppRequest(BaseModel):
    package: str = Field(..., min_length=3, max_length=200, pattern=r"^[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+$")
    activity: str | None = Field(None, min_length=1, max_length=300, pattern=r"^(?:[A-Za-z0-9_.$]+|\.[A-Za-z0-9_.$]+)$")


class AndroidTvAdbFavoriteRequest(BaseModel):
    package: str = Field(..., min_length=3, max_length=200, pattern=r"^[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+$")
    favorite: bool


class AndroidTvAdbPowerRequest(BaseModel):
    action: Literal["wake", "sleep", "power", "reboot"]


@router.get("/status")
async def androidtv_status():
    return app_state.android_tv.build_status()


@router.get("/discover")
async def androidtv_discover():
    try:
        return {"devices": await discover_android_tvs(timeout=4.0)}
    except Exception as exc:
        _LOGGER.error("Android TV discovery error: %s", exc)
        raise HTTPException(500, "Discovery failed")


@router.post("/connect")
async def androidtv_connect(req: AndroidTvHostRequest):
    host = _validate_lan_ip(req.host)
    registry.check_target(host)
    try:
        status = await app_state.android_tv.connect(host)
        await _try_adb_autoconnect(host)
        return status
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.post("/disconnect")
async def androidtv_disconnect():
    await app_state.android_tv.disconnect(clear_host=True)
    return app_state.android_tv.build_status()


@router.post("/pair/start")
async def androidtv_pair_start(req: AndroidTvHostRequest):
    host = _validate_lan_ip(req.host)
    registry.check_target(host)
    try:
        return await app_state.android_tv.start_pairing(host)
    except (CannotConnect, ConnectionClosed):
        raise HTTPException(502, "Could not start pairing")
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.post("/pair/finish")
async def androidtv_pair_finish(req: AndroidTvPairFinishRequest):
    try:
        status = await app_state.android_tv.finish_pairing(req.code.strip().upper())
        host = app_state.android_tv.host
        if host:
            await _try_adb_autoconnect(host)
        return status
    except InvalidAuth:
        raise HTTPException(401, "Invalid pairing code")
    except ConnectionClosed:
        raise HTTPException(409, "Pairing has not been started")
    except CannotConnect:
        raise HTTPException(502, "Could not connect after pairing")


KEY_CODES = {
    **{str(i):7+i for i in range(10)},
    "SEARCH":84, "GUIDE":172, "INFO":165, "SETTINGS":176,
    "APP_SWITCH":187, "CAPTIONS":175,"MEDIA_FAST_FORWARD":90,
    "MEDIA_REWIND":89,"DEL":67,"ENTER":66,
    "DPAD_UP": 19, "DPAD_DOWN": 20, "DPAD_LEFT": 21, "DPAD_RIGHT": 22,
    "DPAD_CENTER": 23, "BACK": 4, "HOME": 3, "MENU": 82, "POWER": 26,
    "SLEEP": 223, "MEDIA_PLAY_PAUSE": 85, "MEDIA_PLAY": 126,
    "MEDIA_PAUSE": 127, "MEDIA_STOP": 86, "MEDIA_NEXT": 87,
    "MEDIA_PREVIOUS": 88, "VOLUME_UP": 24, "VOLUME_DOWN": 25,
    "VOLUME_MUTE": 164, "MUTE": 164, "CHANNEL_UP": 166, "CHANNEL_DOWN": 167,
}
REMOTE_PACKAGE = "com.google.android.tv.remote.service"



def transport(req: Target):
    tv, adb = app_state.android_tv, app_state.android_adb
    if req.mode != "remote" and not req.target:
        raise HTTPException(400, "Select a TV first")
    if req.target and tv.host and req.target != tv.host:
        raise HTTPException(409, "Remote target changed. Select the TV again.")
    if req.mode == "adb" or (req.mode == "auto" and not tv.connected):
        if not adb.enabled or not adb.serial or req.target != adb.host:
            raise HTTPException(409, "No matching ADB device")
        return "adb"
    return "remote"


@router.post("/key")
async def androidtv_key(req: AndroidTvKeyRequest):
    start = time.monotonic()
    async with app_state.input_lock:
        if time.monotonic() - start > .6:
            raise HTTPException(429, "Key expired")
        route = transport(req)
        try:
            if route == "remote":
                options = {"target": req.target} if req.target else {}
                await app_state.android_tv.send_key(req.key, **options)
            else:
                await _adb_call(app_state.android_adb.input_key(req.target, KEY_CODES[req.key]))
        except ConnectionClosed:
            raise HTTPException(503, "Connection lost. Delivery unknown.")
        except ValueError:
            raise HTTPException(409, "TV changed or unsupported key")
        telemetry.observe(route + "_key",start)
        return {"ok": True, "transport": route, "status": "sent", "command_id": uuid.uuid4().hex,
                "elapsed_ms": round((time.monotonic() - start) * 1000)}


@router.post("/text")
async def androidtv_text(req: AndroidTvTextRequest):
    try:
        if transport(req) == "adb":
            adb = app_state.android_adb
            async with adb._lock:
                if adb.host != req.target or await adb._get_state() != "device":
                    raise HTTPException(409, "ADB target unavailable")
                return await _adb_call(adb.send_text(req.text))
        return await app_state.android_tv.send_text(req.text, **({"target": req.target} if req.target else {}))
    except ConnectionClosed:
        raise HTTPException(503, "Android TV not connected")
    except ValueError as exc:
        raise HTTPException(400, str(exc))


async def port_available(host, port):
    try:
        _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), 1.8)
        writer.close()
        await writer.wait_closed()
        return True
    except (TimeoutError, OSError):
        return False


@router.get("/diagnostics")
async def remote_diagnostics(target: str):
    tv, adb = app_state.android_tv, app_state.android_adb
    if target not in (tv.host, adb.host):
        raise HTTPException(409, "Unknown TV")
    host = _validate_lan_ip(target)
    control, pairing = await asyncio.gather(*(port_available(host, p) for p in (6466, 6467)))
    version, enabled, memory, uptime, temperature = None, None, None, None, None
    installed = None
    adb_state = "disabled" if not adb.enabled else "offline"
    network = {}
    load = None
    async with adb._lock:
        if adb.enabled and adb.host == host:
            adb_state = await adb._get_state() or "offline"
        if adb_state=="device":
            # Optional metrics can be restricted by Android. Don't report a
            # permission error from a read-only probe as a connection failure.
            package, mem, up, temp, stats, wifi = await asyncio.gather(*(
                adb._safe_status_part(adb._shell(*args, "2>/dev/null", "||", "true"), "") for args in (
                    ("dumpsys", "package", REMOTE_PACKAGE), ("cat", "/proc/meminfo"),
                    ("cat", "/proc/uptime"), ("cat", "/sys/class/thermal/thermal_zone0/temp"),
                    ("cat","/proc/loadavg"), ("dumpsys", "wifi", "|", "grep", "-m1", "mWifiInfo"))))
            if re.match(r"^\d+\.\d+ ",stats):
                load = stats.split()[:3]
            for label, pattern in (("RSSI",r"RSSI: (-?\d+)"), ("Mbps",r"Link speed: (\d+)"), ("MHz",r"Frequency: (\d+)")):
                match = re.search(pattern,wifi,re.I)
                if match:
                    network[label]=int(match[1])
            installed,enabled,version=package_state(package)
            memory = {k: int(v)//1024 for k, v in re.findall(r"(MemTotal|MemAvailable):\s+(\d+)", mem)}
            uptime = up.split()[0] if up else None
            if temp.strip().isdigit():
                temperature = int(temp.strip()) / (1000 if int(temp.strip()) > 1000 else 1)
    saved = (tv.host==host and tv.load_last_host()==host
             and (tv.storage_dir/"cert.pem").is_file() and (tv.storage_dir/"key.pem").is_file())
    connected=tv.host==host and tv.connected
    reason,hint=guidance(installed=installed, enabled=enabled, version=version, adb_state=adb_state,
                         control=control, pairing=pairing, connected=connected,
                         requires_pairing=tv.error=="Pairing required")
    return dict(fast_keys=adb.fast_keys, fast_ready=adb.keys.ready, host=host, control=control, pairing=pairing, authorized=adb_state=="device", installed=installed, reason=reason,
                remote_connected=connected, adb_state=adb_state, network=network, load=load, paired=tv.paired, pairing_saved=saved,
                version=version, enabled=enabled, memory=memory, uptime=uptime, temperature=temperature, hint=hint)


class FastKeysRequest(BaseModel):
    target: str
    enabled: bool


@router.post("/adb/fast-keys")
async def configure_fast_keys(req: FastKeysRequest):
    result = await _adb_call(app_state.android_adb.configure_keys(req.target, req.enabled))
    await app_state.broadcast_state()
    return result


@router.post("/prepare-keys")
async def prepare_keys(req: Target):
    if not req.target or transport(req) != "adb":
        return {"ready": False}
    return {"ready": await _adb_call(app_state.android_adb.warm_keys(req.target))}


class ServiceAction(BaseModel):
    target: str
    action: Literal["enable", "store", "wake", "sleep"]


@router.post("/adb/service")
async def service_action(req: ServiceAction):
    adb = app_state.android_adb
    async with adb._lock:
        if adb.host != req.target or await adb._get_state() != "device":
            raise HTTPException(409, "ADB target unavailable")
        if req.action == "enable":
            output = await _adb_call(adb._shell("pm", "enable", "--user", "0", REMOTE_PACKAGE))
            if "new state: enabled" not in output:
                raise HTTPException(502, "Cannot enable service")
        elif req.action == "store":
            await _adb_call(adb._shell("am", "start", "-a", "android.intent.action.VIEW",
                                       "-d", "market://details?id=" + REMOTE_PACKAGE, "-p", "com.android.vending"))
        else:
            await _adb_call(adb.power_action(req.action))
        return {"ok": True}


@router.get("/adb/status")
async def androidtv_adb_status():
    return await _adb_call(app_state.android_adb.status())


@router.post("/adb/connect")
async def androidtv_adb_connect(req: AndroidTvAdbConnectRequest):
    host = _validate_lan_ip(req.host)
    registry.check_target(host)
    status = await _adb_call(app_state.android_adb.connect(host, req.port))
    await app_state.broadcast_state()
    return status


@router.post("/adb/pair")
async def androidtv_adb_pair(req: AndroidTvAdbPairRequest):
    host = _validate_lan_ip(req.host)
    registry.check_target(host)
    try:
        status = await _adb_call(app_state.android_adb.pair(host, req.port, req.code.strip()))
        await app_state.broadcast_state()
        return status
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.post("/adb/disconnect")
async def androidtv_adb_disconnect():
    status = await _adb_call(app_state.android_adb.disconnect(clear_host=True))
    await app_state.broadcast_state()
    return status


@router.get("/adb/diagnostics")
async def androidtv_adb_diagnostics():
    return await _adb_call(app_state.android_adb.diagnostics())


@router.get("/adb/current-app")
async def androidtv_adb_current_app():
    return await _adb_call(app_state.android_adb.current_app())


@router.get("/adb/apps")
async def androidtv_adb_apps(refresh: bool = False):
    return {"apps": await _adb_call(app_state.android_adb.list_apps(refresh=refresh))}


class IconRequest(BaseModel):
    target: str = Field(min_length=1, max_length=80)
    packages: list[str] = Field(min_length=1, max_length=32)


@router.post("/adb/apps/icons")
async def app_icons(req: IconRequest):
    adb = app_state.android_adb
    cached = adb._apps_cache
    known = adb._load_favorites() | ({app["package"] for app in cached[1]} if cached else set())
    if not set(req.packages).issubset(known):
        raise HTTPException(400, "Refresh TV applications")
    try:
        return {"icons": await _adb_call(adb.icons.get(adb, req.target, req.packages))}
    except ValueError:
        raise HTTPException(400, "Invalid app selection")


@router.get("/adb/apps/favorites")
async def androidtv_adb_favorites():
    adb = app_state.android_adb
    return {"host": adb.host, "apps": adb.favorite_apps()}


class LaunchRequest(AndroidTvAdbAppRequest):
    target: str | None = Field(None, min_length=1, max_length=80)


@router.post("/adb/apps/launch")
async def androidtv_adb_launch_app(req: LaunchRequest):
    return await _adb_call(app_state.android_adb.launch_app(req.package, req.activity, req.target))


@router.post("/adb/apps/force-stop")
async def androidtv_adb_force_stop_app(req: AndroidTvAdbAppRequest):
    return await _adb_call(app_state.android_adb.force_stop_app(req.package))


class AppSwitch(AndroidTvAdbAppRequest):
    enabled: bool


@router.post("/adb/apps/enabled")
async def app_enabled(req:AppSwitch):
    return await _adb_call(app_state.android_adb.change_enabled(req.package,req.enabled))


@router.post("/adb/apps/uninstall")
async def androidtv_adb_uninstall_app(req: AndroidTvAdbAppRequest):
    return await _adb_call(app_state.android_adb.uninstall_app(req.package))


@router.post("/adb/apps/favorite")
async def androidtv_adb_favorite(req: AndroidTvAdbFavoriteRequest):
    return await _adb_call(app_state.android_adb.set_favorite(req.package, req.favorite))


@router.post("/adb/text")
async def androidtv_adb_text(req: AndroidTvTextRequest):
    try:
        return await _adb_call(app_state.android_adb.send_text(req.text))
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.post("/adb/power")
async def androidtv_adb_power(req: AndroidTvAdbPowerRequest):
    try:
        return await _adb_call(app_state.android_adb.power_action(req.action))
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.get("/adb/screenshot")
async def androidtv_adb_screenshot(
    format: Literal["png", "jpeg", "webp"] = Query("png"),
    max_width: int | None = Query(None, ge=240, le=3840),
    quality: int = Query(60, ge=30, le=95),
):
    data = await _adb_call(
        app_state.android_adb.screenshot(
            image_format=format,
            max_width=max_width,
            quality=quality,
        )
    )
    media_type = {
        "png": "image/png",
        "jpeg": "image/jpeg",
        "webp": "image/webp",
    }[format]
    return Response(
        content=data,
        media_type=media_type,
        headers={"Cache-Control": "no-store"},
    )


def _validate_lan_ip(value: str) -> str:
    host = value.strip()
    ip_part = host.split("%", 1)[0]
    try:
        addr = ipaddress.ip_address(ip_part)
    except ValueError:
        raise HTTPException(400, "Invalid IP address")
    allowed = addr.is_private or addr.is_link_local
    if not allowed or addr.is_loopback or addr.is_multicast or addr.is_unspecified:
        raise HTTPException(400, "IP address not allowed (must be a local LAN IP)")
    return host


async def _adb_call(awaitable):
    try:
        return await awaitable
    except RuntimeError as exc:
        msg = str(exc)
        if "disabled" in msg.lower():
            raise HTTPException(403, msg)
        if "not connected" in msg.lower():
            raise HTTPException(503, msg)
        raise HTTPException(502, msg or "ADB command failed")


async def _try_adb_autoconnect(host: str) -> None:
    adb = app_state.android_adb
    if not adb.enabled or adb.manual_off or adb.host not in (None,host):
        return
    if not adb.host:
        saved=adb.load_last_host()
        adb.host=host
        adb.port=saved[1] if saved and saved[0]==host else adb.default_port
    adb.wakeup.set()


class LinkRequest(BaseModel):
    target: str
    url: str = Field(max_length=2048)


@router.post("/adb/open-link")
async def open_link(req: LinkRequest):
    try:
        parts = urlsplit(req.url)
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username:
            raise ValueError
    except ValueError:
        raise HTTPException(400, "Expected HTTP or HTTPS URL")
    adb = app_state.android_adb
    async with adb._lock:
        if req.target != adb.host or await adb._get_state() != "device":
            raise HTTPException(409, "ADB target unavailable")
        result = await _adb_call(adb._shell("am", "start", "-a", "android.intent.action.VIEW",
                                           "-d", shlex.quote(req.url)))
        if "Error:" in result:
            raise HTTPException(400, "No TV app can handle this link")
        return {"ok": True}


@router.get("/adb/video")
async def video(request: Request, target: str, height: Literal["360","540","720"]="720"):
    """Shared opt-in H.264 preview with a bounded queue per viewer."""
    adb = app_state.android_adb
    if not adb.enabled or not adb.serial or adb.host != target or adb.serial != f"{target}:{adb.port}":
        raise HTTPException(409, "Connect the selected ADB device")
    serial = adb.serial
    adb.preview.check(serial,height)
    chunks=adb.preview.chunks(adb,serial,height,lambda:access.role(request)=="admin")
    return StreamingResponse(chunks, media_type="video/h264",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


class SleepRequest(BaseModel):
    target: str
    minutes: int = Field(ge=0, le=180)


@router.post("/adb/timer")
async def sleep_timer(req: SleepRequest):
    adb = app_state.android_adb
    if not adb.enabled or not adb.serial or adb.host != req.target:
        raise HTTPException(409, "Connect the selected ADB device")
    if app_state.sleep_end and app_state.sleep_end[0] != req.target:
        raise HTTPException(409, "A different TV has an active timer")
    if app_state.sleep_timer:
        app_state.sleep_timer.cancel()
    app_state.sleep_end = None
    if req.minutes:
        serial = adb.serial
        identifier = (await adb._shell("settings", "get", "secure", "android_id")).strip()
        if not re.fullmatch("[0-9a-fA-F]{8,32}", identifier):
            raise HTTPException(409, "Unable to verify TV identity")

        async def sleep():
            try:
                await asyncio.sleep(req.minutes * 60)
                async with adb._lock:
                    if serial != adb.serial or adb.host != req.target:
                        return
                    check = await adb._shell("settings", "get", "secure", "android_id")
                    if check.strip() == identifier:
                        await adb.power_action("sleep")
            except RuntimeError:
                _LOGGER.warning("Sleep timer skipped because TV is unavailable")
            finally:
                if app_state.sleep_timer is asyncio.current_task():
                    app_state.sleep_end = None

        app_state.sleep_timer = asyncio.create_task(sleep())
        app_state.sleep_end = (req.target, time.time() + req.minutes * 60)
    return {"ok": True, "timer": app_state.sleep_end}


@router.get("/adb/timer")
async def get_sleep_timer():
    return {"timer": app_state.sleep_end}


class Profile(BaseModel):
    name: str = Field(min_length=1, max_length=48)
    profile: str | None = None


@router.post("/profiles")
async def save_profile(req: Profile):
    key = req.profile or uuid.uuid4().hex
    if not req.name.strip():
        raise HTTPException(400, "Enter a TV name")
    if req.profile:
        if key not in registry.devices:
            raise HTTPException(404, "Unknown profile")
        registry.labels[key] = req.name.strip()
    else:
        if len(registry.devices) >= 16:
            raise HTTPException(409, "Too many profiles")
        registry.create(key, req.name.strip())
    registry.save()
    await app_state.broadcast_state()
    return {"id": key}


@router.delete("/profiles/{key}")
async def forget_profile(key: str):
    if key == "default" or key not in registry.devices:
        raise HTTPException(409, "Cannot remove primary or missing profile")
    await registry.close(key)
    registry.save()
    await app_state.broadcast_state()
    return {"ok": True}
