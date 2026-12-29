"""Short-lived, profile-local ADB key process. No retries after stdin write."""
import asyncio
import secrets
import time
from pathlib import Path

import telemetry

JAR = Path(__file__).with_name("keys.jar")


class KeyChannel:
    def __init__(self):
        self.process: asyncio.subprocess.Process | None = None
        self.serial: str | None = None
        self.retry_after = 0.0
        self.idle: asyncio.TimerHandle | None = None

    @property
    def ready(self):
        return self.process is not None and self.process.returncode is None

    def _expire(self):
        if self.idle:
            self.idle.cancel()
            self.idle = None
        proc, self.process = self.process, None
        self.serial = None
        if proc and proc.stdin:
            proc.stdin.close()
        return proc

    async def close(self):
        proc = self._expire()
        if proc and proc.returncode is None:
            try:
                await asyncio.wait_for(proc.wait(), 1)
            except TimeoutError:
                if proc.returncode is None:
                    proc.kill()
                await proc.wait()

    def _schedule_close(self):
        if self.idle:
            self.idle.cancel()
        self.idle = asyncio.get_running_loop().call_later(120, self._expire)

    async def prepare(self, adb):
        serial = adb.serial
        if not serial or not JAR.is_file():
            return False
        if self.ready and self.serial == serial:
            self._schedule_close()
            return True
        if time.monotonic() < self.retry_after:
            return False
        await self.close()
        remote = "/data/local/tmp/dashboard-" + secrets.token_hex(12) + ".jar"
        try:
            async with asyncio.timeout(4):
                await adb._adb("-s", serial, "push", str(JAR), remote, timeout=2)
                if adb.serial != serial:
                    return False
                proc = await asyncio.create_subprocess_exec(
                    adb.adb_path, "-s", serial, "shell", "-T",
                    "CLASSPATH=" + remote + ":/system/framework/input.jar",
                    "app_process", "/", "DashboardKeys",
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL, env=adb.environment(),
                )
                self.process = proc
                assert proc.stdout
                if await proc.stdout.readline() != b"READY\n":
                    raise RuntimeError("Unsupported Android input implementation")
                self.serial = serial
                self._schedule_close()
                return True
        except (RuntimeError, OSError, TimeoutError, ValueError):
            await self.close()
            self.retry_after = time.monotonic() + 300
            telemetry.event("Fast ADB unavailable")
            return False
        except asyncio.CancelledError:
            await self.close()
            raise
        finally:
            try:
                await adb._adb("-s", serial, "shell", "rm", "-f", remote, timeout=2)
            except (RuntimeError, OSError):
                telemetry.event("ADB helper cleanup failed")

    async def send(self, serial: str, code: int):
        proc = self.process
        if not proc or not proc.stdin or not proc.stdout or self.serial != serial:
            raise RuntimeError("ADB channel changed")
        if type(code) is not int or not 0 <= code <= 288:
            raise ValueError("Invalid key")
        self._schedule_close()
        try:
            async with asyncio.timeout(2):
                proc.stdin.write(f"{code}\n".encode())
                await proc.stdin.drain()
                if await proc.stdout.readline() != f"SENT {code}\n".encode():
                    raise RuntimeError("Missing ADB response")
        except asyncio.CancelledError:
            await self.close()
            raise
        except (OSError, RuntimeError, TimeoutError, ValueError):
            await self.close()
            raise RuntimeError("ADB connection lost. Delivery unknown.") from None
