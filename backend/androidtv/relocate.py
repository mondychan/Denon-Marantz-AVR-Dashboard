"""Recover a changed DHCP address only after verifying the stored Android ID."""
import asyncio
import ipaddress
import re
import logging
from androidtv.discovery import discover_android_tvs
from androidtv.registry import registry
from config import settings
import telemetry

logger=logging.getLogger(__name__)


async def relocate(item, devices):
    adb,tv=item.android_adb,item.android_tv
    old=adb.host
    if not old or not adb.enabled or not adb.identity_file.is_file() or tv.connected or tv.pairing or adb._observed=="device":
        return
    if item is registry.devices["default"] and settings.android_tv_host:
        return
    identity=adb.identity_file.read_text().strip()
    if not re.fullmatch(r"[a-fA-F0-9]{8,32}",identity):
        return
    def free(host):
        return all(host not in (obj.android_tv.host,obj.android_adb.host) for obj in registry.devices.values())
    record=adb.storage_dir/"mdns.txt"
    if not record.is_file():
        return
    name=record.read_text(encoding="utf-8")
    matches=[]
    for device in devices[:16]:
        if not name or device.get("name")!=name:
            continue
        addr=ipaddress.ip_address(device["ip"])
        if addr.version!=4 or not addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_unspecified or not free(str(addr)):
            continue
        serial=f"{addr}:{adb.port}"
        try:
            # Only inspect devices already authorized by this ADB server.
            if "failed" in (await adb._adb("connect",serial,timeout=4)).lower():
                continue
            if (await adb._adb("-s",serial,"get-state",timeout=3)).strip()!="device":
                continue
            value=await adb._adb("-s",serial,"shell","settings","get","secure","android_id",timeout=4)
            if value.strip()==identity:
                matches.append(str(addr))
        except RuntimeError:
            continue
    if len(matches)!=1:
        return
    host=matches[0]
    async with registry.assignment:
        if (not any(item is obj for obj in registry.devices.values()) or not free(host)
            or old!=adb.host or tv.host not in (None,old) or tv.connected or tv.pairing
            or adb._observed=="device" or adb._lock.locked() or tv._lock.locked()):
            return
        async with adb._lock,tv._lock:
            if tv.connected or tv.pairing or adb.host!=old or adb._observed=="device":
                return
            pending=getattr(adb,"_reconnect_task",None)
            if pending:
                pending.cancel()
            if item.sleep_timer:
                item.sleep_timer.cancel()
                item.sleep_end=None
            if tv.host:
                tv._reset_runtime_state(host)
                tv._save_last_host()
            adb.host=host
            adb.serial=f"{host}:{adb.port}"
            adb._observed=None
            adb._frame=None
            adb._details={}
            adb._apps_cache=None
            adb._last_diag=0
            adb._save_last_host()
            telemetry.event("Android TV · address recovered")
        await item.broadcast_state()


async def watch_addresses():
    while True:
        await asyncio.sleep(90)
        try:
            enrolled=[obj.android_adb for obj in registry.devices.values() if
                      obj.android_adb._observed=="device" and not (obj.android_adb.storage_dir/"mdns.txt").exists()]
            candidates=[obj for obj in registry.devices.values() if
                        obj.android_adb.enabled and obj.android_adb.host and obj.android_adb.identity_file.is_file()
                        and obj.android_adb._observed!="device" and not obj.android_tv.connected]
            if candidates or enrolled:
                devices=await discover_android_tvs()
                for adb in enrolled:
                    names=[device.get("name") for device in devices if device["ip"]==adb.host]
                    if len(names)==1 and names[0] and adb._observed=="device":
                        (adb.storage_dir/"mdns.txt").write_text(names[0],encoding="utf-8")
                for obj in candidates:
                    await relocate(obj,devices)
        except Exception as exc:
            logger.warning("TV rediscovery unavailable (%s)",type(exc).__name__)
