"""One bounded Annex B producer per TV, independent slow-reader eviction."""
import asyncio
import logging
import time

from fastapi import HTTPException
import telemetry

QUALITY = {"360": ("640x360","800000"), "540": ("960x540","1500000"),
           "720": ("1280x720","2500000")}
LOG = logging.getLogger(__name__)


class Preview:
    def __init__(self):
        self.listeners = set()
        self.task = None
        self.serial = None
        self.height = None
        self.prefix = bytearray()

    async def close(self):
        if self.task:
            if not self.task.cancelling():
                self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)

    def publish(self, chunk):
        # Android repeats SPS/PPS at sync frames. Keep the latest decodable
        # prefix only, capped even if the encoder never emits another header.
        self.prefix.extend(chunk)
        pos = self.prefix.rfind(b"\x00\x00\x01\x67")
        if pos > 0:
            del self.prefix[:pos]
        if len(self.prefix) > 1024*1024:
            self.prefix.clear()
        for queue in tuple(self.listeners):
            if queue.full():
                self.drop(queue)
                telemetry.event("Video · slow viewer")
            else:
                queue.put_nowait(chunk)

    def drop(self, queue):
        self.listeners.discard(queue)
        if queue.full():
            while not queue.empty():
                queue.get_nowait()
        queue.put_nowait(None)

    async def chunks(self, adb, serial, height, authorized):
        if serial!=adb.serial or not authorized():
            return
        if self.task and not self.task.done() and not self.listeners:
            previous=self.task
            await asyncio.gather(asyncio.shield(previous),return_exceptions=True)
        if serial!=adb.serial or len(self.listeners)>=8:
            return
        queue = asyncio.Queue(16)
        if not self.task or self.task.done():
            self.serial,self.height = serial,height
            self.task = asyncio.create_task(self.produce(adb,serial,height))
        elif serial!=self.serial or height!=self.height:
            return
        elif self.prefix.startswith(b"\x00\x00\x01\x67"):
            queue.put_nowait(bytes(self.prefix))
        owner=self.task
        self.listeners.add(queue)
        try:
            while serial==adb.serial and authorized():
                chunk=await queue.get()
                if chunk is None or serial!=adb.serial or not authorized():
                    break
                yield chunk
        finally:
            self.listeners.discard(queue)
            if not self.listeners and owner is self.task:
                await self.close()

    def check(self,serial,height):
        if self.listeners and (serial!=self.serial or height!=self.height):
            raise HTTPException(409,f"Preview already streaming at {self.height}p")
        if len(self.listeners)>=8:
            raise HTTPException(429,"Too many viewers")

    async def produce(self,adb,serial,height):
        size,rate=QUALITY[height]
        proc=None
        started=time.monotonic()
        try:
            if serial!=adb.serial or not self.listeners:
                return
            proc=await asyncio.create_subprocess_exec(
                adb.adb_path,"-s",serial,"exec-out","screenrecord",
                "--output-format=h264","--size",size,"--bit-rate",rate,
                "--time-limit","120","-",env=adb.environment(),
                stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL)
            assert proc.stdout is not None
            first=True
            async with asyncio.timeout(125):
                while self.listeners and serial==adb.serial:
                    # Static Android surfaces may produce nothing until the next key.
                    data = await asyncio.wait_for(proc.stdout.read(65536), 12) if first else await proc.stdout.read(65536)
                    if not data or serial!=adb.serial:
                        break
                    if first:
                        telemetry.observe("video_first_bytes",started)
                        first=False
                    self.publish(data)
        except (TimeoutError,OSError) as exc:
            LOG.warning("Video unavailable (%s)",type(exc).__name__)
        finally:
            for queue in tuple(self.listeners):
                self.drop(queue)
            self.prefix.clear()
            if proc:
                if proc.returncode is None:
                    try:
                        proc.kill()
                    except ProcessLookupError:
                        pass
                await asyncio.shield(proc.communicate())
