"""Bounded process-local diagnostics. Never retain request payloads or URLs."""
import asyncio
import logging
import math
import os
import time
from collections import defaultdict, deque
from pathlib import Path

samples = deque(maxlen=1440)
events = deque(maxlen=100)
latency = defaultdict(lambda: deque(maxlen=512))
counts = defaultdict(int)


def observe(name, start):
    latency[name].append(round(1000 * (time.monotonic() - start), 2))
    counts[name] += 1


def event(name):
    now = int(time.time())
    if events and events[-1]["name"] == name and now - events[-1]["at"] < 60:
        events[-1]["count"] += 1
        events[-1]["at"] = now
    else:
        events.append({"at": now, "name": name, "count": 1})


class Warnings(logging.Handler):
    def emit(self, record):
        if record.name.startswith(("denon", "androidtv", "state", "radio", "uvicorn.error")):
            event(record.name + " · " + record.levelname + " · " + record.funcName)


def usage():
    cg = Path("/sys/fs/cgroup")
    try:
        stats = dict(line.split() for line in (cg / "cpu.stat").read_text().splitlines())
        seconds = int(stats["usage_usec"]) / 1e6
        memory = int((cg / "memory.current").read_text())
        mem = dict(line.split() for line in (cg / "memory.stat").read_text().splitlines())
        extra={key+"_mib":round(int(mem.get(key,0))/1048576,2) for key in ("anon","file")}
        extra["total_mib"]=round(memory/1048576,2)
        extra["processes"]=sum(p.name.isdigit() for p in Path("/proc").iterdir())
        return seconds, round(max(0, memory-int(mem.get("inactive_file", 0))) / 1048576, 2), "cgroup", extra
    except (OSError, KeyError, ValueError):
        return time.process_time(), None, "process", {}


async def monitor():
    handler = Warnings(logging.WARNING)
    root = logging.getLogger()
    root.addHandler(handler)
    previous = time.monotonic()
    from androidtv.registry import registry
    from state import app_state
    cpu, _, _, _ = await asyncio.to_thread(usage)
    try:
        while True:
            start = time.monotonic()
            await asyncio.sleep(1)
            now = time.monotonic()
            latency["event_loop"].append(round(max(0, now-start-1)*1000, 2))
            if now - previous >= 60 or not samples:
                current, memory, source, extra = await asyncio.to_thread(usage)
                clients=[obj.android_adb for obj in registry.devices.values()]
                lag=sorted(list(latency["event_loop"])[-60:])
                extra.update(websockets=len(app_state.ws_clients),adb_calls=sum(c.operations for c in clients),
                             viewers=sum(len(c.preview.listeners) for c in clients),
                             lag_p95_ms=lag[math.ceil(.95*len(lag))-1])
                samples.append({**extra,"at": int(time.time()), "cpu": round(max(0,current-cpu)*100/(now-previous), 2),
                                "memory": memory, "source": source, "tasks": len(asyncio.all_tasks())})
                previous, cpu = now, current
    finally:
        root.removeHandler(handler)


def report():
    summary = {}
    for key, values in latency.items():
        data = sorted(values)
        if data:
            summary[key] = {"samples": len(data), "avg": round(sum(data)/len(data),2),
                            "p50": data[(len(data)-1)//2], "p95": data[math.ceil(.95*len(data))-1],
                            "max": data[-1]}
    return {"revision":os.getenv("DASHBOARD_REVISION","dev"),"history": list(samples), "events": list(reversed(events)),
            "latency": summary, "counts": dict(counts)}
