"""Independent TV sessions. The default profile retains existing keys and URLs."""
from __future__ import annotations

import asyncio
import json
import uuid
from contextvars import ContextVar
from pathlib import Path
from typing import Any
import logging
from types import SimpleNamespace

from fastapi import HTTPException, Request

from androidtv.adb_client import AndroidTvAdbClient
from androidtv.remote_client import AndroidTvRemoteClient
from config import settings
from state import app_state as root

current = ContextVar("tv_profile", default=root)


class Selected:
    def __getattr__(self, key):
        return getattr(current.get(), key)

    def __setattr__(self, key, value):
        setattr(current.get(), key, value)


selected = Selected()


class Registry:
    def __init__(self):
        self.path = Path(settings.android_tv_storage_dir) / "devices.json"
        self.devices: dict[str,Any] = {"default": root}
        self.labels = {"default": "Primary TV"}
        self.tasks = {}
        self.assignment=asyncio.Lock()
        self.watch = None

    def snapshot(self):
        return {key: {"name": self.labels[key], "android_tv": obj.android_tv.build_status(),
                      "android_adb": obj.android_adb.build_status()}
                for key, obj in self.devices.items()}

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.labels), encoding="utf-8")
        tmp.replace(self.path)

    def create(self, key, name):
        if uuid.UUID(hex=key).hex != key:
            raise ValueError("Invalid profile ID")
        tv = AndroidTvRemoteClient(
            client_name=settings.android_tv_client_name,
            storage_dir=str(self.path.parent / key), notify=root.broadcast_state)
        adb = AndroidTvAdbClient(
            enabled=settings.android_tv_adb_enabled, adb_path=settings.android_tv_adb_path,
            storage_dir=str(Path(settings.android_tv_adb_storage_dir) / key),
            default_port=settings.android_tv_adb_port)
        tv.host = tv.load_last_host()
        saved = adb.load_last_host()
        if saved and not adb.manual_off and (not tv.host or saved[0] == tv.host):
            adb.host, adb.port = saved
        elif tv.host and adb.enabled and not adb.manual_off:
            adb.host=tv.host
        self.devices[key] = SimpleNamespace(
            android_tv=tv, android_adb=adb, sleep_timer=None, sleep_end=None,
            broadcast_state=root.broadcast_state, input_lock=asyncio.Lock())
        self.labels[key] = name
        if self.watch:
            self.tasks[key] = asyncio.create_task(self.watch(tv, adb))

    def load(self, watch):
        self.watch = watch
        if self.path.is_file():
            try:
                labels=json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(labels,dict) or len(labels)>16:
                    raise ValueError()
                for key,label in labels.items():
                    if not isinstance(label,str) or not label.strip() or len(label)>48 or (key!="default" and uuid.UUID(hex=key).hex!=key):
                        raise ValueError()
            except (OSError,ValueError):
                logging.getLogger(__name__).error("Cannot load TV profiles. Check devices.json")
                self.readonly=True
                return
            for key, label in labels.items():
                if key == "default":
                    self.labels[key] = label
                elif key not in self.devices:
                    self.create(key, label)

    async def close(self, key):
        obj = self.devices.pop(key)
        self.labels.pop(key)
        tasks = [task for task in (self.tasks.pop(key, None), obj.sleep_timer) if task]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await obj.android_tv.disconnect()
        await obj.android_adb.disconnect()

    def check_target(self, host):
        for item in self.devices.values():
            if item is not current.get() and host in (item.android_tv.host, item.android_adb.host):
                raise HTTPException(409, "TV already assigned to another profile")
        item = current.get()
        for client in (item.android_tv, item.android_adb):
            if client.host and host != client.host:
                raise HTTPException(409, "Add a separate TV profile for a different address")


registry = Registry()


async def select_profile(request: Request):
    key = request.headers.get("x-tv-profile", "default")
    if "/profiles" in request.url.path and getattr(registry,"readonly",False):
        raise HTTPException(503,"Repair devices.json first")
    obj = registry.devices.get(key)
    if obj is None:
        raise HTTPException(409, "TV profile no longer available")
    expected = request.headers.get("x-device")
    if expected and expected != obj.android_adb.host:
        raise HTTPException(409, "TV address changed")
    path = request.url.path
    adb = obj.android_adb
    if "/adb/" in path and path.rsplit("/", 1)[-1] not in {"status", "connect", "disconnect", "pair"}:
        if adb.serial and not await adb.verify_identity(adb.serial):
            raise HTTPException(409, "Verify TV identity before using ADB")
    token = current.set(obj)
    try:
        if path.endswith(("/connect","/pair","/pair/start","/disconnect")) or request.method=="DELETE":
            async with registry.assignment:
                if registry.devices.get(key) is not obj:
                    raise HTTPException(409,"Profile removed")
                yield
        else:
            yield
    finally:
        current.reset(token)
