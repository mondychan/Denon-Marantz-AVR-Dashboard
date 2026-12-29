import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from androidtv.adb_client import AndroidTvAdbClient


@pytest.fixture
def adb(tmp_path):
    device=AndroidTvAdbClient(enabled=True, storage_dir=str(tmp_path))
    device.serial="192.168.10.22:5555"
    return device


@pytest.mark.asyncio
async def test_shared_video_and_late_join(monkeypatch,adb):
    reader=asyncio.StreamReader()
    proc=SimpleNamespace(stdout=reader,returncode=None,kill=MagicMock(),communicate=AsyncMock())
    spawn=AsyncMock(return_value=proc)
    monkeypatch.setattr(asyncio,"create_subprocess_exec",spawn)
    preview=adb.preview
    a,b=[preview.chunks(adb,adb.serial,"540",lambda:True) for _ in range(2)]
    header=b"\x00\x00\x01\x67sps"
    reader.feed_data(header)
    assert await asyncio.wait_for(anext(a),1)==header
    assert await asyncio.wait_for(anext(b),1)==header
    with pytest.raises(HTTPException):
        preview.check(adb.serial,"720")
    await a.aclose()
    proc.kill.assert_not_called()
    reader.feed_data(b"next")
    assert await asyncio.wait_for(anext(b),1)==b"next"
    await b.aclose()
    spawn.assert_awaited_once()
    proc.kill.assert_called_once()
    proc.communicate.assert_awaited_once()
    assert not preview.listeners and not preview.prefix


@pytest.mark.asyncio
async def test_slow_viewer_is_evicted(adb):
    slow,fast=asyncio.Queue(2),asyncio.Queue(2)
    adb.preview.listeners.update([slow,fast])
    for n in range(32):
        data=bytes([n])*65536
        adb.preview.publish(data)
        assert fast.get_nowait()==data
    assert slow.get_nowait() is None
    assert len(adb.preview.prefix)<=1024*1024
    assert adb.preview.listeners=={fast}


@pytest.mark.asyncio
async def test_shared_capture_survives_first_cancellation(adb):
    started=asyncio.Event()
    release=asyncio.Event()

    async def capture(*args,**kwargs):
        started.set()
        await release.wait()
        return b"png"

    adb._adb_bytes=AsyncMock(side_effect=capture)
    a,b=[asyncio.create_task(adb.screenshot()) for _ in range(2)]
    await started.wait()
    a.cancel()
    await asyncio.gather(a,return_exceptions=True)
    release.set()
    assert await b==b"png"
    adb._adb_bytes.assert_awaited_once()
    assert not adb._captures
