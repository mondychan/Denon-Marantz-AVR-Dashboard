"""Bounded memory regression test for fast and stalled dashboard clients."""
import argparse
import asyncio
import gc
from unittest.mock import MagicMock
import time
import tracemalloc
from state import AppState


async def run(seconds):
    state=AppState()
    queues=[asyncio.Queue(1) for _ in range(32)]
    for q in queues:
        state.ws_clients[MagicMock()]=q
    tracemalloc.start()
    start=time.monotonic()
    baseline=None
    frames=0
    while time.monotonic()-start<seconds:
        for _ in range(16):
            await state.broadcast_state()
        await asyncio.sleep(.04)
        for q in queues[:16]:
            if not q.empty():
                q.get_nowait()
        frames+=1
        if frames==50:
            gc.collect()
            baseline=tracemalloc.get_traced_memory()[0]
    gc.collect()
    current,peak=tracemalloc.get_traced_memory()
    assert baseline and current-baseline<2*1024*1024
    assert all(q.qsize()==1 for q in queues[16:])
    print(dict(frames=frames,clients=len(queues),growth_bytes=current-baseline,peak_bytes=peak))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--seconds",type=int,default=300)
    asyncio.run(run(parser.parse_args().seconds))
