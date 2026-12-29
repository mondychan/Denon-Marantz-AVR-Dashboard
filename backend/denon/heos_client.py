"""Async HEOS CLI client for media transport controls."""
from __future__ import annotations

import asyncio
import json
import logging
import time
import telemetry
from typing import Any

_LOGGER = logging.getLogger("denon.heos_client")

HEOS_PORT = 1255


class HeosClient:
    """Lightweight HEOS CLI client (port 1255) for media control."""

    def __init__(self, host: str, port: int = HEOS_PORT):
        self._host = host
        self._port = port
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._lock = asyncio.Lock()
        self._pid: int | None = None
        self._browse_lock=asyncio.Lock()
        self.events_available=False
        self.changed=asyncio.Event()

    async def watch_events(self):
        """Keep unsolicited HEOS notifications away from command responses."""
        delay=1
        while True:
            writer=None
            try:
                reader,writer=await asyncio.wait_for(asyncio.open_connection(self._host,self._port),5)
                writer.write(b"heos://system/register_for_change_events?enable=on\r\n")
                await asyncio.wait_for(writer.drain(),3)
                waiting=False
                while True:
                    try:
                        line=await asyncio.wait_for(reader.readline(),60 if self.events_available and not waiting else 6)
                    except TimeoutError:
                        if not self.events_available or waiting:
                            raise
                        writer.write(b"heos://system/heart_beat\r\n")
                        await asyncio.wait_for(writer.drain(),3)
                        waiting=True
                        continue
                    waiting=False
                    if not line:
                        raise ConnectionError()
                    message=json.loads(line).get("heos",{})
                    command=message.get("command","")
                    if command=="system/register_for_change_events":
                        if message.get("result")!="success":
                            return
                        delay=1
                        self.events_available=True
                    elif command in {"event/player_now_playing_changed","event/player_state_changed",
                                     "event/player_queue_changed","event/players_changed"}:
                        self.changed.set()
            except TimeoutError:
                if self.events_available:
                    delay=1
            except (OSError,ValueError):
                pass
            finally:
                self.events_available=False
                if writer:
                    writer.close()
            await asyncio.sleep(delay)
            delay=min(30,delay*2)

    async def connect(self) -> None:
        """Connect and discover player ID."""
        try:
            self._reader, self._writer = await asyncio.wait_for(
                asyncio.open_connection(self._host, self._port), timeout=5
            )
            _LOGGER.info("HEOS connected to %s:%s", self._host, self._port)
            self._pid=None
            # Discover player
            resp = await self._command("player/get_players")
            if resp and "payload" in resp:
                players=resp["payload"]
                matched=[p for p in players if p.get("ip")==self._host]
                if len(players)==1 and not players[0].get("ip"):
                    matched=players
                self._pid=matched[0].get("pid") if len(matched)==1 else None
                if self._pid is None:
                    _LOGGER.warning("No unique local HEOS player. Media controls disabled")
        except Exception as exc:
            _LOGGER.warning("HEOS connection failed: %s", exc)
            self._reader = None
            self._writer = None

    async def disconnect(self) -> None:
        if self._writer:
            try:
                self._writer.close()
                await self._writer.wait_closed()
            except Exception:
                pass
        self._reader = None
        self._writer = None

    @property
    def connected(self) -> bool:
        return self._writer is not None and not self._writer.is_closing()

    @property
    def player_id(self) -> int | None:
        return self._pid

    async def _command(self, cmd: str, params: str = "") -> dict[str, Any] | None:
        """Send a HEOS command and return parsed JSON response."""
        if cmd.startswith("player/") and cmd!="player/get_players" and self._pid is None:
            return None
        async with self._lock:
            if not self._writer or self._writer.is_closing():
                await self._reconnect()
                if not self._writer:
                    return None
            try:
                start = time.monotonic()
                url = f"heos://{cmd}"
                if params:
                    url += f"?{params}"
                self._writer.write(f"{url}\r\n".encode())
                await asyncio.wait_for(self._writer.drain(), timeout=3)

                for _ in range(5):
                    if not self._reader:
                        raise ConnectionError("HEOS disconnected")
                    line = await asyncio.wait_for(self._reader.readline(), timeout=5)
                    data = json.loads(line.decode().strip())
                    reply = data.get("heos", {})
                    if reply.get("command") == cmd and "under process" not in reply.get("message", "").lower():
                        break
                else:
                    raise RuntimeError("No matching HEOS reply")
                telemetry.observe("heos",start)
                _LOGGER.debug("HEOS RX: %s", data)
                return data
            except Exception as exc:
                _LOGGER.warning("HEOS command error (%s): %s", cmd, exc)
                await self.disconnect()
                return None

    async def _reconnect(self) -> None:
        try:
            self._reader, self._writer = await asyncio.wait_for(
                asyncio.open_connection(self._host, self._port), timeout=5
            )
            _LOGGER.info("HEOS reconnected")
        except Exception as exc:
            _LOGGER.warning("HEOS reconnect failed: %s", exc)

    def _pid_param(self) -> str:
        return f"pid={self._pid}" if self._pid else ""

    async def play(self) -> bool:
        resp = await self._command("player/set_play_state", f"{self._pid_param()}&state=play")
        return resp is not None and resp.get("heos", {}).get("result") == "success"

    async def pause(self) -> bool:
        resp = await self._command("player/set_play_state", f"{self._pid_param()}&state=pause")
        return resp is not None and resp.get("heos", {}).get("result") == "success"

    async def stop(self) -> bool:
        resp = await self._command("player/set_play_state", f"{self._pid_param()}&state=stop")
        return resp is not None and resp.get("heos", {}).get("result") == "success"

    async def next_track(self) -> bool:
        resp = await self._command("player/play_next", self._pid_param())
        return resp is not None and resp.get("heos", {}).get("result") == "success"

    async def previous_track(self) -> bool:
        resp = await self._command("player/play_previous", self._pid_param())
        return resp is not None and resp.get("heos", {}).get("result") == "success"

    async def get_play_state(self) -> str | None:
        """Return 'play', 'pause', 'stop', or None."""
        resp = await self._command("player/get_play_state", self._pid_param())
        if resp:
            msg = resp.get("heos", {}).get("message", "")
            for part in msg.split("&"):
                if part.startswith("state="):
                    return part[6:]
        return None

    async def get_now_playing(self) -> dict[str, Any] | None:
        """Return now-playing info."""
        resp = await self._command("player/get_now_playing_media", self._pid_param())
        if resp and "payload" in resp:
            return resp["payload"]
        return None

    async def get_music_sources(self) -> list[dict[str, Any]]:
        """Return available HEOS music sources (streaming services)."""
        resp = await self._command("browse/get_music_sources")
        if resp and "payload" in resp:
            return resp["payload"]
        return []

    async def browse_source(self, sid: int, cid: str | None = None) -> dict[str, Any]:
        """Browse a HEOS music source. Returns {items, count, returned}."""
        empty = {"items": [], "count": 0, "returned": 0}
        # Prevent HEOS command injection via cid parameter
        if cid and ('\r' in cid or '\n' in cid or len(cid) > 1000):
            _LOGGER.warning("Invalid cid rejected (injection or length)")
            return {**empty, "_debug": "invalid_cid"}
        params = f"sid={sid}"
        if cid:
            params += f"&cid={cid}"



        async with self._browse_lock:
            writer=None
            try:
                reader,writer=await asyncio.wait_for(asyncio.open_connection(self._host,self._port,limit=1048576),5)
                writer.write(f"heos://browse/browse?{params}\r\n".encode())
                await asyncio.wait_for(writer.drain(),3)
                debug_lines=[]
                async with asyncio.timeout(8):
                    for _ in range(5):
                        resp=json.loads(await reader.readline())
                        reply=resp.get("heos",{})
                        if reply.get("command")!="browse/browse":
                            continue
                        if reply.get("result")=="fail":
                            return empty
                        if "payload" in resp:
                            break
                    else:
                        return empty
            except (OSError,ValueError) as exc:
                _LOGGER.warning("HEOS browse failed (%s)",type(exc).__name__)
                return empty
            finally:
                if writer:
                    writer.close()

        # Parse count from message string
        msg = resp.get("heos", {}).get("message", "")
        count = 0
        returned = 0
        for part in msg.split("&"):
            if part.startswith("count="):
                try: count = int(part[6:])
                except ValueError: pass
            elif part.startswith("returned="):
                try: returned = int(part[9:])
                except ValueError: pass
        items = resp.get("payload") or []
        result = {"items": items, "count": count, "returned": returned}
        if not items:
            result["_debug"] = debug_lines
            # Sanitize cid for logging to prevent log injection
            safe_cid = (cid or "None").replace('\n', '\\n').replace('\r', '\\r')[:80]
            _LOGGER.warning("HEOS browse returned 0 items for cid=%s", safe_cid)
        return result

    async def play_stream(self, sid: int, mid: str) -> bool:
        """Play a stream directly (e.g., a TuneIn radio station)."""
        if not self._pid:
            return False
        # Prevent HEOS command injection via mid parameter
        if not mid or '\r' in mid or '\n' in mid or len(mid) > 500:
            _LOGGER.warning("Invalid mid rejected (injection or length)")
            return False
        resp = await self._command("browse/play_stream", f"pid={self._pid}&sid={sid}&mid={mid}")
        return resp is not None and resp.get("heos", {}).get("result") == "success"
