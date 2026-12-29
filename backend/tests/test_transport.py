import asyncio
from unittest.mock import AsyncMock

import pytest

from androidtv.adb_client import AdbError, AndroidTvAdbClient
from androidtv.diagnostics import guidance, package_state
from routes.androidtv import AndroidTvKeyRequest, androidtv_key
from state import app_state


@pytest.mark.parametrize("output,expected",[
    ("Unable to find package com.google.android.tv.remote.service",(False,None,None)),
    ("versionName=7.1.1\nUser 0: installed=false enabled=2",(False,None,"7.1.1")),
    ("versionName=4.2\nUser 0: installed=true hidden=false enabled=3",(True,False,"4.2")),
    ("User 0: installed=true enabled=0",(True,True,None)),
    ("Permission denied",(None,None,None)),
])
def test_service_status(output,expected):
    assert package_state(output)==expected


@pytest.mark.parametrize("changes,expected",[
    ({"installed":False},"missing"),({"enabled":False},"disabled"),
    ({"version":"4.9"},"outdated"),({"adb_state":"unauthorized"},"unauthorized"),
    ({"control":False},"control_closed"),
    ({"pairing":False,"requires_pairing":True},"pairing_closed"),
    ({"requires_pairing":True},"pairing_required"),
    ({"connected":True,"pairing":False},"ready"),
    ({"adb_state":"offline","control":False,"pairing":False},"unreachable"),
    ({},"reconnect"),
])
def test_diagnostics(changes,expected):
    values=dict(installed=None,enabled=None,version=None,adb_state="device",
                control=True,pairing=True,connected=False,requires_pairing=False)
    assert guidance(**{**values,**changes})[0]==expected


@pytest.mark.asyncio
async def test_shared_probe_and_identity(tmp_path):
    adb=AndroidTvAdbClient(enabled=True,storage_dir=str(tmp_path))
    adb.host="192.168.10.2"
    adb.serial=adb.host+":5555"
    adb._probe=AsyncMock(return_value="device")
    adb.verify_identity=AsyncMock(return_value=True)
    assert await asyncio.gather(*(adb._get_state() for _ in range(5)))==["device"]*5
    adb._probe.assert_awaited_once()
    adb.verify_identity.assert_awaited_once()
    assert not adb._probes


@pytest.mark.asyncio
async def test_remote_returns_between_two_keys(monkeypatch):
    host="192.168.10.3"
    tv,adb=app_state.android_tv,app_state.android_adb
    for client in (tv,adb):
        monkeypatch.setattr(client,"host",host)
    monkeypatch.setattr(tv,"connected",False)
    monkeypatch.setattr(adb,"enabled",True)
    monkeypatch.setattr(adb,"serial",host+":5555")
    monkeypatch.setattr(tv,"send_key",AsyncMock())
    async def restore(*args):
        tv.connected=True
    monkeypatch.setattr(adb,"input_key",AsyncMock(side_effect=restore))
    req=AndroidTvKeyRequest(key="DPAD_RIGHT",mode="auto",target=host)
    assert (await androidtv_key(req))["transport"]=="adb"
    assert (await androidtv_key(req))["transport"]=="remote"
    tv.send_key.assert_awaited_once_with("DPAD_RIGHT",target=host)
    adb.input_key.assert_awaited_once_with(host,22)


@pytest.mark.asyncio
async def test_manual_disconnect_survives_restart(tmp_path):
    host="192.168.10.8"
    adb=AndroidTvAdbClient(enabled=True,storage_dir=str(tmp_path))
    await adb.disconnect(clear_host=True)
    again=AndroidTvAdbClient(enabled=True,storage_dir=str(tmp_path))
    assert again.manual_off
    again.host=host
    again._connect=AsyncMock()
    await again.recover(host,5555)
    again._connect.assert_not_called()
    await again.connect(host,5555)
    assert not again.manual_off
    again._connect.assert_awaited_once_with(host,5555)


@pytest.mark.asyncio
async def test_unauthorized_does_not_prompt_repeatedly(tmp_path):
    adb=AndroidTvAdbClient(enabled=True,storage_dir=str(tmp_path))
    adb.host="192.168.10.8"
    adb.serial=adb.host+":5555"
    adb._probe=AsyncMock(return_value="unauthorized")
    adb._connect=AsyncMock()
    assert await adb._get_state()=="unauthorized"
    for _ in range(3):
        await adb.recover(adb.host,5555)
    adb._connect.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["pair", "text"])
async def test_sensitive_adb_errors(monkeypatch, tmp_path, operation):
    adb = AndroidTvAdbClient(enabled=True, storage_dir=str(tmp_path))
    adb.serial = "192.168.10.8:5555"
    proc = AsyncMock()
    proc.returncode = 1
    proc.communicate.return_value = (b"", b"error: 456789")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock(return_value=proc))
    with pytest.raises(AdbError) as error:
        if operation == "pair":
            await adb.pair("192.168.10.8", 1234, "456789")
        else:
            await adb.send_text("456789")
    assert "456789" not in str(error.value)
    assert "456789" not in str(adb.build_status())


@pytest.mark.asyncio
async def test_favorite_rejects_stale_profile_target(tmp_path):
    adb = AndroidTvAdbClient(enabled=True, storage_dir=str(tmp_path))
    adb.host = "192.168.10.8"
    adb.serial = adb.host + ":5555"
    adb._shell = AsyncMock()
    adb._save_favorites({"org.xbmc.kodi"})
    assert adb.favorite_apps()[0]["package"] == "org.xbmc.kodi"
    with pytest.raises(AdbError, match="Wrong ADB target"):
        await adb.launch_app("org.xbmc.kodi", target="192.168.10.9")
    adb._shell.assert_not_called()
