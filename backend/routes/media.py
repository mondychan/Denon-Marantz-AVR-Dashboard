"""HEOS media control endpoints."""
from __future__ import annotations

import json
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from state import app_state

router = APIRouter(prefix="/api/v1/media", tags=["media"])


@router.post("/play")
async def media_play():
    if not app_state.heos:
        raise HTTPException(503, "HEOS not connected")
    ok = await app_state.heos.play()
    if not ok:
        raise HTTPException(502, "Play command failed")
    return {"ok": True}


@router.post("/pause")
async def media_pause():
    if not app_state.heos:
        raise HTTPException(503, "HEOS not connected")
    ok = await app_state.heos.pause()
    if not ok:
        raise HTTPException(502, "Pause command failed")
    return {"ok": True}


@router.post("/stop")
async def media_stop():
    if not app_state.heos:
        raise HTTPException(503, "HEOS not connected")
    ok = await app_state.heos.stop()
    if not ok:
        raise HTTPException(502, "Stop command failed")
    return {"ok": True}


@router.post("/next")
async def media_next():
    if not app_state.heos:
        raise HTTPException(503, "HEOS not connected")
    ok = await app_state.heos.next_track()
    if not ok:
        raise HTTPException(502, "Next command failed")
    return {"ok": True}


@router.post("/previous")
async def media_previous():
    if not app_state.heos:
        raise HTTPException(503, "HEOS not connected")
    ok = await app_state.heos.previous_track()
    if not ok:
        raise HTTPException(502, "Previous command failed")
    return {"ok": True}


@router.get("/now-playing")
async def media_now_playing():
    """Return cached now-playing info (updated by background poller)."""
    return app_state.media_state


# ── Radio Browser ─────────────────────────────────────────────────────────────

import asyncio
import logging
import time

_LOGGER = logging.getLogger("radio")

TUNEIN_SID = 3
_BROWSE_CACHE: dict[str, tuple[float, dict]] = {}  # key → (timestamp, result)
_INDEX: dict[str, list] = {}
_BYTES: dict[str, int] = {}
_MAX_BYTES = 8 * 1024 * 1024


def _drop(key):
    _INDEX.pop(key, None)
    _BYTES.pop(key, None)
    _BROWSE_CACHE.pop(key, None)


def _expire():
    for key, (stamp, _) in list(_BROWSE_CACHE.items()):
        if time.monotonic() - stamp >= _CACHE_TTL:
            _drop(key)


_CACHE_TTL = 3600  # 1 hour
_preload_task: asyncio.Task | None = None
_preload_receiver = None


async def _cache_browse(cid: str | None = None) -> dict:
    """Browse and cache a single CID. Returns the result."""
    _expire()
    cache_key = f"{getattr(app_state.heos, '_host', '')}:{cid or '__root__'}"
    now = time.monotonic()
    if cache_key in _BROWSE_CACHE:
        ts, cached = _BROWSE_CACHE[cache_key]
        if now - ts < _CACHE_TTL and cached.get("items"):
            return cached
    if not app_state.heos:
        raise HTTPException(503, "HEOS not connected")
    receiver=app_state.heos
    result = await receiver.browse_source(TUNEIN_SID, cid)
    if receiver is not app_state.heos:
        raise HTTPException(409,"Receiver changed")
    if result.get("items"):
        size=len(json.dumps(result,ensure_ascii=False).encode())
        if size > _MAX_BYTES:
            return result
        _drop(cache_key)
        while len(_BROWSE_CACHE) >= 96 or sum(_BYTES.values()) + size > _MAX_BYTES:
            _drop(next(iter(_BROWSE_CACHE)))
        _BYTES[cache_key] = size
        _INDEX[cache_key] = [((item.get("name") or "").casefold(),item)
                             for item in result["items"] if item.get("playable")=="yes" and item.get("mid")]
        _BROWSE_CACHE[cache_key] = (now, result)
    return result


def schedule_preload():
    global _preload_task,_preload_receiver
    if _preload_task and not _preload_task.done():
        if _preload_receiver is app_state.heos:
            return
        _preload_task.cancel()
    _preload_receiver=app_state.heos
    _preload_task=asyncio.create_task(preload_radio_stations(app_state.heos))


async def stop_preload():
    if _preload_task and not _preload_task.done():
        _preload_task.cancel()
        await asyncio.gather(_preload_task,return_exceptions=True)


async def preload_radio_stations(receiver) -> None:
    """Preload Local Radio, Trending, and Music genres for one receiver."""
    async def browse(cid=None):
        if receiver is not app_state.heos:
            raise HTTPException(409,"Receiver changed")
        return await _cache_browse(cid)
    try:
        if not app_state.heos or not app_state.heos.connected:
            _LOGGER.info("Radio preload: HEOS not connected, skipping")
            return

        _LOGGER.info("Radio preload: starting...")
        t0 = time.time()
        total = 0

        top = await browse()
        if not top.get("items"):
            _LOGGER.warning("Radio preload: no top-level categories")
            return

        # Preload Local Radio + Trending (direct station lists)
        for cat_name in ("Local Radio", "Trending"):
            cat = next((i for i in top["items"] if cat_name in i.get("name", "")), None)
            if cat and cat.get("cid"):
                result = await browse(cat["cid"])
                n = len([i for i in result.get("items", []) if i.get("playable") == "yes"])
                total += n
                _LOGGER.info("Radio preload: %s → %d stations", cat_name, n)
                await asyncio.sleep(0.5)

        # Preload Music genre station lists
        music = next((i for i in top["items"] if i.get("name") == "Music"), None)
        if music and music.get("cid"):
            genres = await browse(music["cid"])
            for genre in genres.get("items", []):
                if genre.get("container") == "yes" and genre.get("cid"):
                    result = await browse(genre["cid"])
                    n = len([i for i in result.get("items", []) if i.get("playable") == "yes"])
                    total += n
                    await asyncio.sleep(0.3)

        _LOGGER.info("Radio preload: done — %d stations cached in %.1fs", total, time.time() - t0)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        _LOGGER.warning("Radio preload error: %s", exc)


@router.get("/radio/browse")
async def radio_browse(cid: str | None = None):
    """Browse TuneIn radio directory. Omit cid for top-level categories."""
    if not app_state.heos:
        raise HTTPException(503, "HEOS not connected")
    return await _cache_browse(cid)


@router.get("/radio/count")
async def radio_count():
    _expire()
    prefix=str(getattr(app_state.heos,"_host",""))+":"
    ids={item["mid"] for key,stations in _INDEX.items() if key.startswith(prefix) for _,item in stations}
    return {"cached_stations":len(ids),"refreshing":bool(_preload_receiver is app_state.heos and _preload_task and not _preload_task.done())}


@router.get("/radio/search")
async def radio_search(q: str = ""):
    """Search across all cached radio stations. Preloading is optional."""
    query = q.strip().casefold()
    if len(query) < 2:
        return {"results": [], "cached_stations": 0}

    words = query.split()
    results = []
    seen = set()
    all_mids = set()

    _expire()
    for _key, stations in _INDEX.items():
        if not _key.startswith(str(getattr(app_state.heos, "_host", "")) + ":"):
            continue
        for name_lower,item in stations:
            all_mids.add(item["mid"])
            if item["mid"] in seen:
                continue
            if all(w in name_lower for w in words):
                results.append(item)
                seen.add(item["mid"])

    return {"results": results, "cached_stations": len(all_mids)}


@router.post("/radio/refresh")
async def radio_refresh():
    """Clear radio cache and re-preload stations in background."""
    if _preload_receiver is app_state.heos and _preload_task and not _preload_task.done():
        return {"ok":True}
    for key in list(_BROWSE_CACHE):
        if key.startswith(str(getattr(app_state.heos, "_host", "")) + ":"):
            _drop(key)
    schedule_preload()
    return {"ok": True}


class RadioPlayRequest(BaseModel):
    mid: str = Field(..., min_length=1, max_length=500, pattern=r"^[^\r\n]+$",
                     description="Station media ID (e.g. 's280354')")


@router.post("/radio/play")
async def radio_play(req: RadioPlayRequest):
    """Play a TuneIn radio station by media ID."""
    if not app_state.heos:
        raise HTTPException(503, "HEOS not connected")
    # Play uses the main HEOS connection (same player session)
    ok = await app_state.heos.play_stream(TUNEIN_SID, req.mid)
    if not ok:
        raise HTTPException(502, "Failed to play station")
    return {"ok": True}
