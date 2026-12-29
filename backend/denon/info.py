"""On-demand Denon web control information. Query only the connected receiver."""
import asyncio
import re
import ipaddress
import time
from defusedxml import ElementTree as ET
import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from state import app_state

router = APIRouter(prefix="/api/v1/receiver")
_cache = {}
_lock = asyncio.Lock()
DISTANCE = "FL FR C SW SW2 SW3 SW4 SL SR SBL SBR SB FWL FWR FHL FHR FDL FDR TFL TFR TML TMR SDL SDR TRL TRR SHL SHR RHL RHR BDL BDR CH TS".split()
GROUPS = ["Front","Center","Surround","Surround Back","Front Wide","Front Height","Front Dolby",
          "Top Front","Top Middle","Surround Dolby","Top Rear","Surround Height","Rear Height",
          "Back Dolby","Center Height","Top Surround"]
CONFIG = GROUPS[:2] + ["Subwoofer"] + GROUPS[2:4] + ["Rear count"] + GROUPS[4:]
PAGES = {"signal": ("general",12), "names": ("general",7), "sizes": ("speakers",3),
         "distances": ("speakers",4), "crossovers": ("speakers",6), "preset": ("speakers",11),
         "delay": ("audio",6), "audyssey": ("audio",9)}


def host():
    client = app_state.telnet
    if not client or not client.connected or client.host == "mock":
        raise HTTPException(503, "Connect a receiver first")
    try:
        addr = ipaddress.ip_address(client.host)
    except ValueError:
        raise HTTPException(400,"Receiver information requires a LAN IP")
    if not addr.is_private or addr.is_loopback or addr.is_unspecified or addr.is_link_local:
        raise HTTPException(400, "Invalid receiver address")
    return f"[{addr}]" if addr.version == 6 else str(addr)


def fields(node):
    if node is None:
        return {}
    result = {}
    for child in node:
        value = " · ".join(t.strip() for t in child.itertext() if t.strip())
        if value and value.strip(" ->") and child.get("display") != "1":
            result[child.tag] = value[:500]
    return result


def signal_details(root):
    audio = fields(root.find("Audio"))
    video = fields(root.find("Video/HDMISignalInfo"))
    paths = {}
    for name in ("Resolution", "HDR", "ColorSpace", "Colorimetry", "PixelDepth", "FRLRate"):
        parts = re.split(r"->|→", video.get(name, ""), maxsplit=1)
        if len(parts) == 2 and any(part.strip(" -") for part in parts):
            paths[name] = [part.strip() if part.strip(" -") else None for part in parts]
    # Only explicitly named output channels count. Input Format and CV trims
    # describe different things and must never light up an output.
    outputs = None
    for tag in ("ActiveSpeakers", "ActiveOutputChannels"):
        node = root.find("Audio/" + tag)
        if node is None or node.get("display") == "1":
            continue
        tokens = re.split(r"[, /;]+", (node.text or "").strip().upper())
        for child in node:
            if child.get("display") == "1":
                continue
            value = (child.text or "").strip().upper()
            if value in ("ON", "TRUE", "1"):
                tokens.append(child.tag.upper())
            elif child.tag.lower() in ("channel", "speaker"):
                tokens.append(value)
        names = {("SW" if item == "SW1" else item) for item in tokens}
        matched = [name for name in DISTANCE if name in names]
        if matched:
            outputs = matched
            break
    return {"audio": audio, "video": video, "paths": paths, "outputs": outputs,
            "monitor": fields(root.find("Video/HDMIMonitor1")),
            "monitor2": fields(root.find("Video/HDMIMonitor2"))}


_live = {}


@router.get("/signal")
async def live_signal():
    address = host()
    def context():
        state = app_state.telnet.state if app_state.telnet else {}
        return (host(), state.get("source"), state.get("power"))
    expected = context()
    if expected[2] is not True:
        return {"host": address, "standby": True}
    async with _lock:
        if expected != context():
            raise HTTPException(409, "Receiver changed")
        if _live.get("context") == expected and time.monotonic() < _live["until"]:
            return _live["data"]
        try:
            async with httpx.AsyncClient(base_url=f"https://{address}:10443", verify=False, trust_env=False, timeout=5) as client:
                result = await read(client, "live")
        except (httpx.HTTPError, ET.ParseError, ValueError):
            raise HTTPException(503, "Signal information unavailable")
        if expected != context():
            raise HTTPException(409, "Receiver changed")
        result.update(host=address, source=expected[1], at=int(time.time()))
        _live.update(context=expected, data=result, until=time.monotonic()+2)
        return result


def decode(key, root):
    if key == "live":
        return signal_details(root)
    if key == "signal":
        return {name: fields(root.find(path)) for name, path in (
            ("Audio","Audio"), ("HDMI input → output","Video/HDMISignalInfo"),
            ("Monitor 1 capabilities","Video/HDMIMonitor1"), ("Monitor 2 capabilities","Video/HDMIMonitor2"),
            ("Firmware","Firmware"),("Zone 3","Zone/Zone3"))}
    if key == "names":
        return [item.findtext("Name") for item in root.findall("Item")]
    if key == "preset":
        return root.text
    if key in ("distances", "crossovers", "sizes"):
        mapping = {"distances":DISTANCE,"crossovers":GROUPS,"sizes":CONFIG}[key]
        result = {}
        for node in root.findall("Speaker" if key=="sizes" else "List/Speaker"):
            index = int(node.get("index", "-1"))
            if not 0 <= index < len(mapping) or node.get("display") in ("1","2"):
                continue
            if key == "sizes":
                if index in (2,5):
                    continue
                value = {"1":"None","2":"Small","3":"Large"}.get(node.findtext("Value"))
            elif key == "distances":
                value = f"{int(node.text)/100:.2f} m"
            else:
                value = f"{node.text} Hz"
            if value:
                result[mapping[index]] = value
        if key == "crossovers" and root.findtext("Selection") == "1":
            return {"All": root.findtext("All","—")+" Hz"}
        return result
    return fields(root)


async def read(client, key):
    group, number = PAGES["signal" if key == "live" else key]
    response = await client.get(f"/ajax/{group}/get_config",params={"type":number})
    response.raise_for_status()
    if len(response.content)>524288:
        raise ValueError("Receiver response too large")
    return decode(key, ET.fromstring(response.content))


@router.get("/info")
async def info(refresh: bool=False):
    address = host()
    requested=time.monotonic()
    async with _lock:
        if address!=host():
            raise HTTPException(409,"Receiver changed")
        if (not refresh or requested<_cache.get("finished",0)) and _cache.get("host")==address and time.monotonic() < _cache["expires"]:
            return _cache["data"]
        result = {"host":address, "unavailable":[]}
        async with httpx.AsyncClient(base_url=f"https://{address}:10443",verify=False,trust_env=False,timeout=9) as client:
            for key in PAGES:
                if address != host():
                    raise HTTPException(409,"Receiver changed")
                try:
                    result[key] = await read(client,key)
                except (httpx.HTTPError, ET.ParseError, ValueError, TypeError):
                    result["unavailable"].append(key)
        if address!=host():
            raise HTTPException(409,"Receiver changed")
        _cache.update(host=address,data=result,finished=time.monotonic(),expires=time.monotonic()+15)
        return result


class LipSync(BaseModel):
    enabled: bool


@router.post("/lip-sync")
async def lip_sync(body:LipSync):
    address=host()
    value="1" if body.enabled else "2"
    async with _lock, httpx.AsyncClient(base_url=f"https://{address}:10443",verify=False,trust_env=False,timeout=9) as client:
        try:
            before=await read(client,"delay")
            if before.get("AutoLipSync") not in ("1","2") or host()!=address:
                raise HTTPException(409,"Auto Lip Sync unavailable")
            if before["AutoLipSync"]!=value:
                _cache.clear()
                response=await client.get("/ajax/audio/set_config",params={"type":6,"data":f"<AutoLipSync>{value}</AutoLipSync>"})
                response.raise_for_status()
                await asyncio.sleep(.35)
                if (await read(client,"delay")).get("AutoLipSync")!=value:
                    raise HTTPException(502,"Receiver did not confirm Lip Sync")
            return {"ok":True}
        except (httpx.HTTPError,ET.ParseError,ValueError):
            raise HTTPException(502,"Could not verify Lip Sync")
