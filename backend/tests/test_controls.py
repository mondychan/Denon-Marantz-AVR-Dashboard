from unittest.mock import AsyncMock
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from config import settings
from main import app
from state import app_state
from routes import media
from androidtv.adb_client import AndroidTvAdbClient,AdbError


@pytest.mark.asyncio
async def test_zone3_independent_limit(telnet_client,monkeypatch):
    client=telnet_client
    before=client.state.get("volume")
    for line in ["Z3ON","Z340","Z3MUOFF","Z3CD","Z3SLP030"]:
        await client._parse(line)
    assert client.state["extended"]["Zone 3 volume"]=="40"
    assert client.state["extended"]["Zone 3 source"]=="CD"
    assert client.state.get("volume")==before
    monkeypatch.setattr(settings,"zone3_limit",40)
    assert not await client.send("Z341")
    assert not await client.send("Z3UP")
    assert await client.send("Z3DOWN")


def test_command_ack_and_target(monkeypatch,telnet_client):
    monkeypatch.setattr(app_state,"telnet",telnet_client)
    with TestClient(app).websocket_connect("/api/v1/ws") as ws:
        ws.receive_json()
        for target,accepted in [("192.168.1.3",False),(telnet_client.host,True)]:
            ws.send_json({"id":7,"target":target,"command":"MV?"})
            data=ws.receive_json()
            assert data["id"]==7 and data["accepted"] is accepted
        telnet_client._writer.write.assert_called_once()


@pytest.mark.asyncio
async def test_radio_budget_and_isolation(monkeypatch):
    for key in ["_INDEX","_BYTES","_BROWSE_CACHE"]:
        monkeypatch.setattr(media,key,{})
    heos=SimpleNamespace(_host="one",browse_source=AsyncMock(return_value={
        "items":[{"name":"Český rozhlas","playable":"yes","mid":"1"}]}))
    monkeypatch.setattr(app_state,"heos",heos)
    monkeypatch.setattr(media,"_MAX_BYTES",120)
    for i in range(10):
        await media._cache_browse(str(i))
    assert len(media._INDEX)==len(media._BROWSE_CACHE)==1
    assert (await media.radio_search("ČESKÝ"))["cached_stations"]==1
    heos._host="two"
    assert not (await media.radio_search("ČESKÝ"))["results"]


@pytest.mark.asyncio
async def test_launcher_protection(tmp_path):
    adb=AndroidTvAdbClient(enabled=True,storage_dir=str(tmp_path))
    adb.serial="192.168.1.2:5555"
    adb._shell=AsyncMock(side_effect=["package:tv.launcher","tv.launcher/.Home"])
    with pytest.raises(AdbError):
        await adb.change_enabled("tv.launcher",False)
    assert adb._shell.await_count==2


@pytest.mark.asyncio
async def test_empty_radio_refresh_finishes(monkeypatch):
    for key in ["_INDEX","_BYTES","_BROWSE_CACHE"]:
        monkeypatch.setattr(media,key,{})
    heos=SimpleNamespace(_host="room",connected=True,browse_source=AsyncMock(return_value={"items":[]}))
    monkeypatch.setattr(app_state,"heos",heos)
    monkeypatch.setattr(media,"_preload_receiver",None)
    monkeypatch.setattr(media,"_preload_task",None)
    await media.radio_refresh()
    await media.radio_refresh()
    assert (await media.radio_count())["refreshing"]
    await media._preload_task
    assert (await media.radio_count())=={"refreshing":False,"cached_stations":0}
    heos.browse_source.assert_awaited_once()
