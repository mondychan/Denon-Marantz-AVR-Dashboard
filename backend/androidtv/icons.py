"""Fetch only launcher artwork from the selected TV, without transferring APKs."""
import asyncio
import base64
import re
import secrets
import time

from androidtv.key_channel import JAR

PACKAGE = re.compile(r"[a-zA-Z0-9_]+(?:\.[a-zA-Z0-9_]+)+")


def parse_icons(output, requested):
    result = {}
    for line in output.splitlines():
        name, _, data = line.partition(" ")
        if name not in requested or len(data) > 65536:
            continue
        try:
            raw = base64.b64decode(data, validate=True)
        except ValueError:
            continue
        if raw.startswith(b"\x89PNG\r\n\x1a\n") and raw[16:24] == (96).to_bytes(4, "big") * 2:
            result[name] = "data:image/png;base64," + data
    return result


class IconCache:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.items = {}
        self.serial = None

    async def get(self, adb, target, packages):
        async with self.lock:
            serial = adb.serial
            if not serial or target != adb.host or adb._observed != "device":
                raise RuntimeError("ADB not connected to selected TV")
            if self.serial != serial:
                self.items.clear()
                self.serial = serial
            now = time.monotonic()
            names = list(dict.fromkeys(packages))
            if len(names) > 32 or any(len(n)>200 or not PACKAGE.fullmatch(n) for n in names):
                raise ValueError("Invalid app selection")
            missing = [n for n in names if self.items.get(n, (0,))[0] <= now]
            if missing and JAR.is_file():
                remote = "/data/local/tmp/dashboard-icons-" + secrets.token_hex(12) + ".jar"
                try:
                    await adb._adb("-s", serial, "push", str(JAR), remote, timeout=4)
                    if serial != adb.serial:
                        raise RuntimeError("TV changed")
                    output = await adb._adb("-s", serial, "exec-out", "env", "CLASSPATH=" + remote,
                                            "app_process", "/", "DashboardIcons", *missing, timeout=12)
                    if serial != adb.serial or target != adb.host:
                        raise RuntimeError("TV changed")
                    icons = parse_icons(output, missing)
                    for name in missing:
                        self.items[name] = (now + (3600 if name in icons else 60), icons.get(name))
                    while len(self.items) > 128:
                        del self.items[next(iter(self.items))]
                finally:
                    try:
                        await adb._adb("-s", serial, "shell", "rm", "-f", remote, timeout=3)
                    except RuntimeError:
                        pass
            return {n: self.items[n][1] for n in names if n in self.items and self.items[n][1]}
