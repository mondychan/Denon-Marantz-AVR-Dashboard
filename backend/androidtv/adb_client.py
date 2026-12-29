"""Safe ADB helper for Android TV diagnostics and app launching."""
from __future__ import annotations

import asyncio
import io
import json
import logging
import os
import re
import time
import shlex
import telemetry
from androidtv.video import Preview
from androidtv.key_channel import KeyChannel
from androidtv.icons import IconCache
from pathlib import Path
from typing import Any

_LOGGER = logging.getLogger(__name__)

_PACKAGE_RE = re.compile(r"^[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+$")
_COMPONENT_RE = re.compile(r"^([A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+)/(?:[A-Za-z0-9_.$]+|\.[A-Za-z0-9_.$]+)$")
_CURRENT_COMPONENT_RE = re.compile(
    r"((?:[A-Za-z0-9_]+\.)+[A-Za-z0-9_]+)/(?:[A-Za-z0-9_.$]+|\.[A-Za-z0-9_.$]+)"
)
_IP_RE = re.compile(r"\binet\s+(\d{1,3}(?:\.\d{1,3}){3})/")


class AdbError(RuntimeError):
    """Raised when an ADB operation fails."""


class AndroidTvAdbClient:
    """Narrow ADB wrapper for a single Android TV device."""

    def __init__(
        self,
        *,
        enabled: bool,
        adb_path: str = "adb",
        storage_dir: str = "/data/adb",
        default_port: int = 5555,
    ) -> None:
        self.enabled = enabled
        self.adb_path = adb_path
        self.storage_dir = Path(storage_dir)
        self.default_port = default_port
        self.host: str | None = None
        self.port = default_port
        self.serial: str | None = None
        self.last_error: str | None = None
        self._lock = asyncio.Lock()
        self._status_lock = asyncio.Lock()
        self._capture_lock = asyncio.Lock()
        self._frame = None
        self._frame_time = 0.0
        self._observed = None
        self.identity_file = self.storage_dir / "identity.txt"
        self._identity_lock = asyncio.Lock()
        self._apps_cache = None
        self._details = {}
        self._diagnostics = {}
        self._last_diag = 0.0
        self._last_check = 0.0
        self._verified_at = None
        self._probes = {}
        self.wakeup=asyncio.Event()
        self.manual_off=(self.storage_dir/"disconnected").exists()
        self._connection_lock=asyncio.Lock()
        self.capture_ms = 0
        self.convert_ms = 0
        self.operations = 0
        self.preview = Preview()
        self.keys = KeyChannel()
        self.icons = IconCache()
        self.fast_file = self.storage_dir / "fast-keys"
        self.fast_keys = self.fast_file.exists()
        self._captures = {}

    @property
    def statefile(self) -> Path:
        return self.storage_dir / "state.json"

    @property
    def favorites_file(self) -> Path:
        return self.storage_dir / "favorites.json"

    def load_last_host(self) -> tuple[str, int] | None:
        try:
            data = json.loads(self.statefile.read_text(encoding="utf-8"))
            host = data.get("host")
            port = int(data.get("port") or self.default_port)
            if host:
                return host, port
        except Exception:
            return None
        return None

    async def connect(self, host: str, port: int | None = None) -> dict[str, Any]:
        async with self._connection_lock:
            self._require_enabled()
            (self.storage_dir/"disconnected").unlink(missing_ok=True)
            self.manual_off=False
            return await self._connect(host,port)

    async def recover(self,host,port):
        async with self._connection_lock:
            if (self.manual_off or self.host!=host or self.port!=port or
                    self._observed in {"device","unauthorized","identity_unverified"}):
                return
            await self._connect(host,port)

    async def _connect(self, host: str, port: int | None = None) -> dict[str, Any]:
        self._require_enabled()
        port = port or self.default_port
        serial = f"{host}:{port}"
        async with self._lock:
            await self.keys.close()
            out = await self._adb("connect", serial, timeout=10)
            self.host = host
            self.port = port
            self.serial = serial
            self._observed = None
            self._verified_at=None
            self._apps_cache = None
            self._details = {}
            self._frame = None
            self._last_diag = 0.0
            self._save_last_host()
            if "unable" in out.lower() or "failed" in out.lower():
                self.last_error = out.strip() or "ADB connect failed"
                raise AdbError(self.last_error)
            else:
                self.last_error = None
        await self._wait_for_device(timeout=12)
        return await self.status()

    async def pair(self, host: str, port: int, code: str) -> dict[str, Any]:
        self._require_enabled()
        pair_code = code.strip()
        if not re.fullmatch(r"[A-Za-z0-9]{4,12}", pair_code):
            raise ValueError("Invalid pairing code")
        serial = f"{host}:{port}"
        async with self._lock:
            out = await self._adb("pair", serial, pair_code, timeout=20)
            if not out.strip().lower().startswith(("successfully paired", "paired to")):
                self.last_error = "ADB pairing failed"
                raise AdbError(self.last_error)
            self.last_error = None
        return {"ok": True, "host": host, "pair_port": port}

    async def disconnect(self, *, clear_host: bool = False) -> dict[str, Any]:
        async with self._connection_lock, self._lock:
            return await self._disconnect(clear_host)

    async def _disconnect(self, clear_host):
        await self.keys.close()
        await self.preview.close()
        if self.enabled and self.serial:
            try:
                await self._adb("disconnect", self.serial, timeout=5)
            except Exception as exc:
                self.last_error = str(exc)
        if clear_host:
            self.manual_off=True
            self.storage_dir.mkdir(parents=True,exist_ok=True)
            (self.storage_dir/"disconnected").touch()
            self._delete_last_host()
        self.host = None
        self.serial = None
        self._observed = None
        self._frame = None
        return self.build_status(connected=False, authorized=False)

    async def status(self) -> dict[str, Any]:
        async with self._status_lock:
            async with self._lock:
                return await self._status()

    async def _status(self) -> dict[str, Any]:
        base = self.build_status()
        if not self.enabled:
            return base
        available = bool(self.serial) or await self._adb_available()
        base["adb_available"] = available
        if not available:
            return base
        if not self.serial:
            return base
        state = await self._get_state()
        connected = state == "device"
        authorized = state == "device"
        base.update({"state": state, "connected": connected, "authorized": authorized, "verified_at": self._verified_at})
        if connected:
            async def details_cached():
                if not self._details:
                    self._details = await self.device_details()
                return self._details

            async def diagnostics_cached():
                if time.monotonic() - self._last_diag >= 60 or not self._last_diag:
                    self._diagnostics = await self.diagnostics()
                    self._last_diag = time.monotonic()
                return self._diagnostics

            details, current_app, diagnostics = await asyncio.gather(
                self._safe_status_part(details_cached(), {}),
                self._safe_status_part(self.current_app(), {"package": None, "activity": None, "name": None}),
                self._safe_status_part(diagnostics_cached(), {}),
            )
            base.update(details)
            base["current_app"] = current_app
            base["diagnostics"] = diagnostics
        return base

    def build_status(
        self,
        *,
        connected: bool | None = None,
        authorized: bool | None = None,
    ) -> dict[str, Any]:
        known_connected = bool(self.serial and self._observed == "device") if connected is None else connected
        known_authorized = bool(self.serial and self._observed == "device") if authorized is None else authorized
        return {
            "enabled": self.enabled,
            "adb_available": None,
            "host": self.host,
            "port": self.port,
            "serial": self.serial,
            "connected": known_connected,
            "authorized": known_authorized,
            "state": "device" if known_connected else self._observed,
            "auto_connect":not self.manual_off,
            "fast_keys": self.fast_keys,
            "verified_at":self._verified_at if self.serial else None,
            "model": None,
            "android_version": None,
            "build": None,
            "resolution": None,
            "current_app": None,
            "diagnostics": {},
            "last_error": self.last_error,
        }

    async def device_details(self) -> dict[str, Any]:
        self._require_connected()
        model, version, build, size = await asyncio.gather(
            self._shell("getprop", "ro.product.model"),
            self._shell("getprop", "ro.build.version.release"),
            self._shell("getprop", "ro.build.display.id"),
            self._shell("wm", "size"),
        )
        return {
            "model": model.strip() or None,
            "android_version": version.strip() or None,
            "build": build.strip() or None,
            "resolution": self._parse_resolution(size),
        }

    async def diagnostics(self) -> dict[str, Any]:
        self._require_connected()
        ping, storage, ip = await asyncio.gather(
            self._shell("echo", "ok"),
            self._shell("df", "-k", "/data"),
            self._shell("ip", "-f", "inet", "addr", "show"),
        )
        return {
            "ping": ping.strip() == "ok",
            "storage": self._parse_storage(storage),
            "wifi_ip": self._parse_ip(ip),
            "last_error": self.last_error,
        }

    async def current_app(self) -> dict[str, str | None]:
        self._require_connected()
        output = await self._shell("dumpsys", "window", "windows")
        component = self._extract_component(output)
        if not component:
            output = await self._shell("dumpsys", "activity", "activities")
            component = self._extract_component(output)
        package, activity = self._split_component(component)
        return {"package": package, "activity": activity, "name": self._display_name(package)}

    async def list_apps(self, refresh=False) -> list[dict[str, Any]]:
        self._require_connected()
        if refresh:
            self.icons.items.clear()
        if self._apps_cache and not refresh:
            expiry, cached = self._apps_cache
            if time.monotonic() < expiry:
                return cached
        output = await self._shell(
            "cmd",
            "package",
            "query-activities",
            "--brief",
            "-a",
            "android.intent.action.MAIN",
            "-c",
            "android.intent.category.LAUNCHER",
        )
        output += "\n" + await self._safe_status_part(
            self._shell("cmd", "package", "query-activities", "--brief", "-a",
                        "android.intent.action.MAIN", "-c", "android.intent.category.LEANBACK_LAUNCHER"), ""
        )
        favorites = self._load_favorites()
        apps: dict[str, dict[str, Any]] = {}
        for line in output.splitlines():
            component = self._extract_component(line)
            if not component:
                continue
            package, activity = self._split_component(component)
            if not package:
                continue
            apps[package] = {
                "package": package,
                "activity": activity,
                "name": self._display_name(package),
                "favorite": package in favorites,
            }
        disabled=await self._safe_status_part(self._shell("pm","list","packages","-3","-d","--user","0"),"")
        for line in disabled.splitlines():
            package=line.removeprefix("package:").strip()
            if _PACKAGE_RE.fullmatch(package):
                apps[package]={"package":package,"activity":None,"disabled":True,
                               "name":self._display_name(package),"favorite":package in favorites}
        result = sorted(apps.values(), key=lambda item: (not item["favorite"], item["name"].lower()))
        self._apps_cache = (time.monotonic() + 180, result)
        return result

    def favorite_apps(self):
        return [{"package": pkg, "name": self._display_name(pkg)}
                for pkg in sorted(self._load_favorites())]

    async def launch_app(self, package: str, activity: str | None = None, target: str | None = None):
        async with self._lock:
            await self._check_target(target or self.host or "")
            return await self._launch_app(package, activity)

    async def _launch_app(self, package: str, activity: str | None) -> dict[str, Any]:
        self._require_connected()
        self._validate_package(package)
        if activity:
            component = f"{package}/{activity}"
            self._validate_component(component)
            await self._shell(
                "am",
                "start",
                "-a",
                "android.intent.action.MAIN",
                "-c",
                "android.intent.category.LAUNCHER",
                "-f",
                "0x10200000",
                "-n",
                component,
            )
        else:
            await self._shell(
                "monkey",
                "-p",
                package,
                "-c",
                "android.intent.category.LAUNCHER",
                "1",
            )
        return {"ok": True}

    async def force_stop_app(self, package: str) -> dict[str, Any]:
        self._require_connected()
        self._validate_package(package)
        await self._shell("am", "force-stop", package)
        return {"ok": True}

    async def _check_manageable(self,package):
        self._require_connected()
        self._validate_package(package)
        installed=await self._shell("pm","list","packages","-3","--user","0")
        if "package:"+package not in installed.splitlines() or package.startswith(("com.google.android.tv.remote","io.github.wingedpanther.cleanmytv")):
            raise AdbError("Only downloaded, non-essential apps can be changed")
        launchers=await self._shell("cmd","package","query-activities","--brief","-a",
                                    "android.intent.action.MAIN","-c","android.intent.category.HOME")
        if "/" not in launchers or package+"/" in launchers:
            raise AdbError("Home apps are protected or could not be verified")

    async def change_enabled(self,package,enabled):
        async with self._lock:
            self._validate_package(package)
            if not enabled:
                await self._check_manageable(package)
            else:
                disabled=await self._shell("pm","list","packages","-3","-d","--user","0")
                if "package:"+package not in disabled.splitlines():
                    raise AdbError("Not a disabled downloaded app")
            action="enable" if enabled else "disable-user"
            result=await self._shell("pm",action,"--user","0",package)
            self._apps_cache=None
            if ("new state: enabled" if enabled else "new state: disabled-user") not in result:
                raise AdbError("TV did not confirm the change")
            return {"ok":True}

    async def uninstall_app(self, package: str) -> dict[str, Any]:
        self._apps_cache = None
        self._require_connected()
        self._validate_package(package)
        await self._check_manageable(package)
        if "Success" not in await self._shell("pm", "uninstall", "--user","0",package):
            raise AdbError("Removal not confirmed")
        return {"ok": True}

    async def set_favorite(self, package: str, favorite: bool) -> dict[str, Any]:
        self._validate_package(package)
        favorites = self._load_favorites()
        if favorite:
            favorites.add(package)
        else:
            favorites.discard(package)
        self._apps_cache = None
        self._save_favorites(favorites)
        return {"ok": True, "package": package, "favorite": favorite}

    async def send_text(self, text: str) -> dict[str, Any]:
        self._require_connected()
        if "\r" in text or "\n" in text:
            raise ValueError("Text must be a single line")
        encoded = self._encode_input_text(text)
        await self._shell("input", "text", shlex.quote(encoded))
        return {"ok": True}

    async def power_action(self, action: str) -> dict[str, Any]:
        self._require_connected()
        if action == "wake":
            await self._shell("input", "keyevent", "KEYCODE_WAKEUP")
        elif action == "sleep":
            await self._shell("input", "keyevent", "KEYCODE_SLEEP")
        elif action == "power":
            await self._shell("input", "keyevent", "KEYCODE_POWER")
        elif action == "reboot":
            await self._adb("-s", self._serial(), "reboot", timeout=5)
        else:
            raise ValueError("Unsupported power action")
        return {"ok": True}

    async def screenshot(
        self,
        *,
        image_format: str = "png",
        max_width: int | None = None,
        quality: int = 60,
    ) -> bytes:
        self._require_connected()
        serial = self._serial()
        key=(serial,image_format,max_width,quality)
        if key not in self._captures:
            self._captures[key]=[asyncio.create_task(self._capture(*key)),0]
        shared=self._captures[key]
        shared[1]+=1
        task=shared[0]
        try:
            return await asyncio.shield(task)
        finally:
            shared[1]-=1
            if not shared[1]:
                del self._captures[key]
                if not task.done():
                    task.cancel()
                    await asyncio.gather(task,return_exceptions=True)

    async def _capture(self,serial,image_format,max_width,quality):
        async with self._capture_lock:
            if serial != self.serial:
                raise AdbError("TV changed")
            start = time.monotonic()
            if self._frame is None or start - self._frame_time >= .45:
                frame = await self._adb_bytes("-s", serial, "exec-out", "screencap", "-p", timeout=15)
                if self.serial != serial:
                    raise AdbError("TV changed")
                self._frame = frame
                self._frame_time = time.monotonic()
                asyncio.get_running_loop().call_later(.5, self._expire_frame, self._frame_time)
                self.capture_ms = round((self._frame_time - start) * 1000)
            before = time.monotonic()
            result = await self._resize(self._frame, image_format, max_width, quality)
            self.convert_ms = round((time.monotonic() - before) * 1000)
            return result

    def _expire_frame(self, timestamp):
        if timestamp == self._frame_time:
            self._frame = None

    async def _resize(self, data, image_format, max_width, quality):
        normalized_format = image_format.lower()
        if normalized_format == "png" and not max_width:
            return data
        return await asyncio.to_thread(self._convert_screenshot,
            data,
            image_format=normalized_format,
            max_width=max_width,
            quality=quality,
        )

    async def verify_identity(self, serial: str | None) -> bool:
        async with self._identity_lock:
            if not serial or self.serial != serial:
                return False
            try:
                # Prefer the binder service. Older boxes need the settings executable.
                try:
                    value = (await self._adb("-s", serial, "shell", "cmd", "settings", "get",
                                             "secure", "android_id", timeout=4)).strip()
                except AdbError:
                    value = ""
                if not re.fullmatch("[0-9a-fA-F]{8,32}", value):
                    value = (await self._adb("-s", serial, "shell", "settings", "get",
                                             "secure", "android_id", timeout=4)).strip()
                if not re.fullmatch("[0-9a-fA-F]{8,32}", value) or self.serial != serial:
                    return False
                if self.identity_file.exists():
                    return self.identity_file.read_text().strip() == value
                self.storage_dir.mkdir(parents=True, exist_ok=True)
                tmp = self.identity_file.with_suffix(".tmp")
                tmp.write_text(value)
                tmp.replace(self.identity_file)
                return True
            except (OSError, AdbError):
                return False

    async def _get_state(self) -> str | None:
        serial=self.serial
        if not serial:
            return None
        if serial not in self._probes:
            self._probes[serial]=[asyncio.create_task(self._observe(serial)),0]
        shared=self._probes[serial]
        task=shared[0]
        shared[1]+=1
        try:
            return await asyncio.shield(task)
        finally:
            shared[1]-=1
            if not shared[1]:
                del self._probes[serial]
                if not task.done():
                    task.cancel()
                    await asyncio.gather(task,return_exceptions=True)

    async def _observe(self,serial: str) -> str | None:
        result = await self._probe()
        if self.serial != serial:
            return None
        if result == "device" and not await self.verify_identity(serial):
            result = "identity_unverified"
            self.last_error = "TV identity changed or unavailable. Check the device."
        if self.serial != serial:
            return None
        self._observed = result
        self._verified_at=int(time.time())
        self._last_check = time.monotonic()
        return result

    async def _check_target(self, host: str):
        if not host or self.host != host or self.serial != f"{host}:{self.port}":
            raise AdbError("Wrong ADB target")
        if time.monotonic() - self._last_check > 2 or self._observed != "device":
            if await self._get_state() != "device":
                raise AdbError("ADB not connected or unauthorized")
        elif not await self.verify_identity(self.serial):
            self._observed = "identity_unverified"
            raise AdbError("TV identity unavailable or changed")

    async def input_key(self, host: str, code: int):
        async with self._lock:
            await self._check_target(host)
            if self.fast_keys:
                cold = not self.keys.ready
                prepared = await self.keys.prepare(self)
                if cold:
                    # Starting a new transport may span an ADB reconnect.
                    await self._check_target(host)
                if prepared:
                    await self.keys.send(self._serial(), code)
                    return
            await self._shell("input", "keyevent", str(code))

    async def warm_keys(self, host: str):
        async with self._lock:
            if not self.fast_keys or self.host != host or self.manual_off:
                return False
            if self.keys.ready and self.keys.serial == self.serial:
                return True
            await self._check_target(host)
            return await self.keys.prepare(self)

    async def configure_keys(self, host: str, enabled: bool):
        async with self._lock:
            if host != self.host:
                raise AdbError("Wrong ADB target")
            if enabled:
                await self._check_target(host)
                self.keys.retry_after = 0
                if not await self.keys.prepare(self):
                    raise AdbError("Fast keys unavailable on this TV")
                self.fast_file.touch()
            else:
                self.fast_file.unlink(missing_ok=True)
                await self.keys.close()
            self.fast_keys = enabled
            return {"fast_keys": enabled, "ready": self.keys.ready}

    async def _probe(self) -> str | None:
        if not self.serial:
            return None
        try:
            return (await self._adb("-s", self.serial, "get-state", timeout=5)).strip()
        except AdbError as exc:
            msg = str(exc)
            self.last_error = msg
            if "unauthorized" in msg.lower():
                return "unauthorized"
            if "offline" in msg.lower():
                return "offline"
            return None

    async def _wait_for_device(self, timeout: float = 12) -> bool:
        deadline = asyncio.get_running_loop().time() + timeout
        last_state: str | None = None
        while asyncio.get_running_loop().time() < deadline:
            last_state = await self._get_state()
            if last_state in ("unauthorized","identity_unverified"):
                raise AdbError("Accept the debugging prompt on the TV" if last_state=="unauthorized" else "Verify TV identity")
            if last_state == "device":
                self.last_error = None
                return True
            await asyncio.sleep(1)
        self.last_error = f"ADB device not ready after connect (state: {last_state or 'unknown'})"
        raise AdbError(self.last_error)

    async def _safe_status_part(self, awaitable, fallback):
        try:
            return await awaitable
        except Exception as exc:
            self.last_error = str(exc) or exc.__class__.__name__
            _LOGGER.debug("ADB status detail failed: %s", self.last_error)
            return fallback

    async def _adb_available(self) -> bool:
        try:
            await self._adb("version", timeout=5)
            return True
        except Exception as exc:
            self.last_error = str(exc)
            return False

    async def _shell(self, *args: str) -> str:
        return await self._adb("-s", self._serial(), "shell", *args)

    async def _adb(self, *args: str, timeout: float = 8) -> str:
        data = await self._adb_bytes(*args, timeout=timeout)
        return data.decode(errors="replace")

    def environment(self) -> dict[str, str]:
        env = os.environ.copy()
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        android_home = self.storage_dir / ".android"
        android_home.mkdir(parents=True, exist_ok=True)
        env["HOME"] = str(self.storage_dir)
        env["ANDROID_USER_HOME"] = str(self.storage_dir)
        env["ADB_VENDOR_KEYS"] = str(android_home / "adbkey")
        return env

    async def _adb_bytes(self, *args: str, timeout: float = 8) -> bytes:
        self._require_enabled()
        self.operations += 1
        started = time.monotonic()
        env = self.environment()
        try:
            proc = await asyncio.create_subprocess_exec(
                self.adb_path,
                *args,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )
        except OSError as exc:
            self.last_error = f"Could not start adb: {exc}"
            raise AdbError(self.last_error)
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.CancelledError:
            if proc.returncode is None:
                proc.kill()
            await proc.communicate()
            raise
        except asyncio.TimeoutError:
            if proc.returncode is None:
                proc.kill()
            await proc.communicate()
            raise AdbError("ADB command timed out")
        if proc.returncode != 0:
            if args[:1] == ("pair",) or args[2:5] == ("shell", "input", "text"):
                message = "ADB pairing failed" if args[0] == "pair" else "ADB text input failed"
            else:
                message = stderr.decode(errors="replace").strip() or stdout.decode(errors="replace").strip()
            self.last_error = message or f"ADB exited with {proc.returncode}"
            raise AdbError(self.last_error)
        telemetry.observe("adb",started)
        return stdout

    def _serial(self) -> str:
        if not self.serial:
            raise AdbError("ADB device is not connected")
        return self.serial

    def _require_enabled(self) -> None:
        if not self.enabled:
            raise AdbError("ADB integration is disabled")

    def _require_connected(self) -> None:
        self._require_enabled()
        if not self.serial:
            raise AdbError("ADB device is not connected")

    def _save_last_host(self) -> None:
        try:
            self.storage_dir.mkdir(parents=True, exist_ok=True)
            self.statefile.write_text(
                json.dumps({"host": self.host, "port": self.port}),
                encoding="utf-8",
            )
        except Exception as exc:
            _LOGGER.warning("Failed to save ADB state: %s", exc)

    def _delete_last_host(self) -> None:
        try:
            self.statefile.unlink()
        except FileNotFoundError:
            pass
        except Exception as exc:
            _LOGGER.warning("Failed to delete ADB state: %s", exc)

    def _load_favorites(self) -> set[str]:
        try:
            data = json.loads(self.favorites_file.read_text(encoding="utf-8"))
            return {pkg for pkg in data.get("packages", []) if _PACKAGE_RE.match(pkg)}
        except Exception:
            return set()

    def _save_favorites(self, favorites: set[str]) -> None:
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.favorites_file.write_text(
            json.dumps({"packages": sorted(favorites)}),
            encoding="utf-8",
        )

    def _validate_package(self, package: str) -> None:
        if not _PACKAGE_RE.match(package):
            raise ValueError("Invalid package name")

    def _validate_component(self, component: str) -> None:
        if not _COMPONENT_RE.match(component):
            raise ValueError("Invalid activity component")

    def _extract_component(self, text: str) -> str | None:
        match = _CURRENT_COMPONENT_RE.search(text)
        return match.group(0) if match else None

    def _split_component(self, component: str | None) -> tuple[str | None, str | None]:
        if not component or "/" not in component:
            return None, None
        package, activity = component.split("/", 1)
        return package, activity

    def _display_name(self, package: str | None) -> str | None:
        if not package:
            return None
        tail = package.rsplit(".", 1)[-1]
        replacements = {
            "android": "Android",
            "youtube": "YouTube",
            "kodi": "Kodi",
            "plex": "Plex",
            "netflix": "Netflix",
            "spotify": "Spotify",
            "disneyplus": "Disney+",
        }
        return replacements.get(tail.lower(), tail.replace("_", " ").title())

    def _parse_resolution(self, output: str) -> str | None:
        match = re.search(r"(\d{3,5})x(\d{3,5})", output)
        return match.group(0) if match else None

    def _parse_storage(self, output: str) -> dict[str, Any] | None:
        for line in output.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 5:
                try:
                    return {
                        "size_kb": int(parts[1]),
                        "used_kb": int(parts[2]),
                        "available_kb": int(parts[3]),
                        "used_percent": parts[4],
                    }
                except ValueError:
                    return None
        return None

    def _parse_ip(self, output: str) -> str | None:
        for match in _IP_RE.finditer(output):
            ip = match.group(1)
            if not ip.startswith("127."):
                return ip
        return None

    def _encode_input_text(self, text: str) -> str:
        if not text.isascii() or not text.isprintable():
            raise ValueError("ADB text requires ASCII. Use Remote for accented characters.")
        return text.replace(" ", "%s")

    def _convert_screenshot(
        self,
        data: bytes,
        *,
        image_format: str,
        max_width: int | None,
        quality: int,
    ) -> bytes:
        try:
            from PIL import Image
        except ImportError as exc:
            raise AdbError("Pillow is required for optimized screenshots") from exc

        if image_format not in {"png", "jpeg", "webp"}:
            raise ValueError("Unsupported screenshot format")
        quality = max(30, min(int(quality), 95))
        with Image.open(io.BytesIO(data),formats=["PNG"]) as image:
            if image.width*image.height > 16777216:
                raise ValueError("Screenshot too large")
            image.load()
            if max_width and image.width > max_width:
                ratio = max_width / image.width
                size = (max_width, max(1, round(image.height * ratio)))
                image = image.resize(size, Image.Resampling.BILINEAR)
            output = io.BytesIO()
            if image_format == "png":
                image.save(output, format="PNG", optimize=True)
            elif image_format == "webp":
                image.save(output, format="WEBP", quality=quality, method=4)
            else:
                if image.mode not in ("RGB", "L"):
                    image = image.convert("RGB")
                image.save(output, format="JPEG", quality=quality, optimize=True)
            return output.getvalue()
