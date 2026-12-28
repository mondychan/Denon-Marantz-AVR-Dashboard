from types import SimpleNamespace
from unittest.mock import AsyncMock,MagicMock

import pytest

from androidtv.adb_client import AndroidTvAdbClient
from androidtv.registry import registry
from androidtv.relocate import relocate
from denon.heos_client import HeosClient
from config import settings


@pytest.mark.asyncio
async def test_heos_matches_local_player(monkeypatch):
    client=HeosClient("192.168.10.3")
    monkeypatch.setattr("asyncio.open_connection",AsyncMock(return_value=(None,MagicMock())))
    client._command=AsyncMock(return_value={"payload":[{"pid":1,"ip":"192.168.10.4"},{"pid":2,"ip":client._host}]})
    await client.connect()
    assert client.player_id==2
    client._command.return_value={"payload":[{"pid":1},{"pid":2}]}
    await client.connect()
    assert client.player_id is None


@pytest.mark.asyncio
async def test_relocation_needs_matching_id(tmp_path,monkeypatch):
    import asyncio
    monkeypatch.setattr(settings,"android_tv_host","")
    adb=AndroidTvAdbClient(enabled=True,storage_dir=str(tmp_path))
    adb.identity_file.write_text("01020304")
    (tmp_path/"mdns.txt").write_text("Box")
    adb.host="192.168.10.2"
    tv=SimpleNamespace(host=None,connected=False,pairing=False,_lock=asyncio.Lock())
    item=SimpleNamespace(android_adb=adb,android_tv=tv,sleep_timer=None,broadcast_state=AsyncMock())
    monkeypatch.setattr(registry,"devices",{"default":item})
    devices=[{"ip":"192.168.10.3","name":"Box"}]
    adb._adb=AsyncMock(side_effect=["connected","device","09090909","connected","device","01020304"])
    await relocate(item,devices)
    assert adb.host=="192.168.10.2"
    await relocate(item,devices)
    assert adb.host=="192.168.10.3"
    assert adb.load_last_host()==("192.168.10.3",5555)
