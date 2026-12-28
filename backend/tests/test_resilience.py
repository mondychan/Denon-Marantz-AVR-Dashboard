import asyncio
from unittest.mock import AsyncMock

import pytest
from androidtvremote2 import ConnectionClosed
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

from androidtv.adb_client import AndroidTvAdbClient
from config import settings
from denon.telnet_client import DenonTelnetClient
from main import app
from routes.androidtv import AndroidTvKeyRequest, androidtv_key
from state import AppState, app_state

HOST = "192.168.1.40"


@pytest.mark.asyncio
async def test_auto_and_ambiguous_delivery(monkeypatch):
    tv = app_state.android_tv
    adb = app_state.android_adb
    monkeypatch.setattr(tv, "host", HOST)
    monkeypatch.setattr(tv, "connected", False)
    monkeypatch.setattr(adb, "enabled", True)
    monkeypatch.setattr(adb, "host", HOST)
    monkeypatch.setattr(adb, "serial", HOST + ":5555")
    monkeypatch.setattr(adb, "input_key", AsyncMock())
    request = AndroidTvKeyRequest(key="DPAD_CENTER", mode="auto", target=HOST)
    assert (await androidtv_key(request))["transport"] == "adb"
    adb.input_key.assert_awaited_once_with(HOST, 23)
    monkeypatch.setattr(tv, "connected", True)
    monkeypatch.setattr(tv, "send_key", AsyncMock(side_effect=ConnectionClosed()))
    with pytest.raises(HTTPException) as error:
        await androidtv_key(request)
    assert error.value.status_code == 503
    assert adb.input_key.await_count == 1
    monkeypatch.setattr(tv, "connected", False)
    monkeypatch.setattr(adb, "host", "192.168.1.41")
    with pytest.raises(HTTPException) as error:
        await androidtv_key(request)
    assert error.value.status_code == 409
    assert adb.input_key.await_count == 1


@pytest.mark.asyncio
async def test_shared_capture(monkeypatch):
    adb = AndroidTvAdbClient(enabled=True)
    adb.serial = HOST + ":5555"
    capture = AsyncMock(return_value=b"frame")
    monkeypatch.setattr(adb, "_adb_bytes", capture)
    assert await asyncio.gather(adb.screenshot(), adb.screenshot()) == [b"frame", b"frame"]
    assert capture.await_count == 1


@pytest.mark.asyncio
async def test_initial_failure_schedules_retry(monkeypatch):
    client = DenonTelnetClient(HOST)
    monkeypatch.setattr(asyncio, "open_connection", AsyncMock(side_effect=ConnectionRefusedError))
    with pytest.raises(ConnectionRefusedError):
        await client.connect()
    assert client._reconnect_task and not client._reconnect_task.done()
    await client.disconnect()
    assert client._reconnect_task.done()


@pytest.mark.asyncio
async def test_queue_keeps_newest_only():
    state = AppState()
    slow, fast = asyncio.Queue(1), asyncio.Queue(1)
    state.ws_clients = {1: slow, 2: fast}
    for _ in range(3):
        await state.broadcast_state()
        await asyncio.sleep(.035)
        latest = fast.get_nowait()
    assert slow.get_nowait() == latest


@pytest.mark.asyncio
async def test_access(monkeypatch):
    monkeypatch.setattr(settings, "admin_token", "test-token")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        assert (await ac.get("/api/v1/metrics")).status_code == 403
        assert (await ac.post("/api/v1/session", json={"token":"test-token"})).status_code == 200
        assert (await ac.get("/api/v1/metrics")).status_code == 200
        assert (await ac.get("/api/v1/metrics", headers={"Origin":"http://test.invalid"})).status_code == 403
        await ac.delete("/api/v1/session")
        assert (await ac.get("/api/v1/metrics")).status_code == 403


@pytest.mark.asyncio
async def test_extended_state(telnet_client):
    await telnet_client._parse("PSDELAY 030")
    assert telnet_client.state["extended"]["PSDELAY"] == "030"
    await telnet_client._parse("Z3OFF")
    assert telnet_client.state["extended"]["Zone 3 power"] == "OFF"


@pytest.mark.asyncio
async def test_real_receiver_lifecycle(monkeypatch):
    from denon.heos_client import HeosClient
    import calibration

    ready = asyncio.Event()

    async def accept(reader, writer):
        try:
            while await reader.readuntil(b"\r"):
                writer.write(b"ZMOFF\rMV35\r")
                await writer.drain()
                ready.set()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()

    server = await asyncio.start_server(accept, "127.0.0.1", 0)
    monkeypatch.setattr(settings, "denon_telnet_port", server.sockets[0].getsockname()[1])
    monkeypatch.setattr(HeosClient, "connect", AsyncMock())
    monkeypatch.setattr(calibration, "fetch_speaker_calibration", AsyncMock(return_value={"FL": 1.5}))
    state = AppState()
    async with server:
        try:
            await asyncio.wait_for(state.connect_to_host("127.0.0.1"), 15)
            await asyncio.wait_for(ready.wait(), 1)
            assert state.telnet.connected
            assert state.build_status()["volume"] == 35
            assert state.speaker_calibration == {"FL": 1.5}
        finally:
            if state._media_poll_task:
                state._media_poll_task.cancel()
                await asyncio.gather(state._media_poll_task, return_exceptions=True)
            if state.telnet:
                await state.telnet.disconnect()


def test_tls_proxy_origin():
    from main import trusted_origin
    assert trusted_origin("https://dashboard.test", "dashboard.test", False)
    assert trusted_origin("http://dashboard.test:8181", "dashboard.test:8181", False)
    assert not trusted_origin("https://dashboard.test.invalid", "dashboard.test", False)
    assert not trusted_origin("http://dashboard.test", "dashboard.test", True)
