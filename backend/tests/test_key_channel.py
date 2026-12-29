import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from androidtv.adb_client import AndroidTvAdbClient
from androidtv import key_channel

pytestmark = pytest.mark.asyncio


@pytest.fixture
def device(tmp_path, monkeypatch):
    client = AndroidTvAdbClient(enabled=True, storage_dir=str(tmp_path))
    client.host = "192.168.10.2"
    client.serial = client.host + ":5555"
    client._check_target = AsyncMock()
    client._adb = AsyncMock()
    client._shell = AsyncMock()
    monkeypatch.setattr(key_channel, "JAR", tmp_path / "keys.jar")
    key_channel.JAR.touch()
    return client


def process(monkeypatch, *lines):
    proc = MagicMock(returncode=None)
    proc.stdout.readline = AsyncMock(side_effect=lines)
    proc.stdin.drain = AsyncMock()
    proc.wait = AsyncMock()
    spawn = AsyncMock(return_value=proc)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    return proc, spawn


async def test_reuse_and_close(device, monkeypatch):
    proc, spawn = process(monkeypatch, b"READY\n", b"SENT 22\n", b"SENT 21\n")
    await device.configure_keys(device.host, True)
    assert device.fast_file.exists()
    assert device._adb.await_args_list[0].args[2] == "push"
    assert device._adb.await_args_list[1].args[3:5] == ("rm", "-f")
    for code in (22, 21):
        await device.input_key(device.host, code)
    assert device._check_target.await_count == 3
    assert proc.stdin.write.call_count == 2
    spawn.assert_awaited_once()
    await device.configure_keys(device.host, False)
    proc.stdin.close.assert_called_once()
    assert not device.fast_file.exists()
    assert not device.keys.ready


async def test_lost_ack_never_replays(device, monkeypatch):
    proc, _ = process(monkeypatch, b"READY\n", b"")
    await device.configure_keys(device.host, True)
    with pytest.raises(RuntimeError, match="Delivery unknown"):
        await device.input_key(device.host, 23)
    proc.stdin.write.assert_called_once_with(b"23\n")
    device._shell.assert_not_awaited()
    assert not device.keys.ready


async def test_unavailable_before_delivery_can_use_standard_input(device, monkeypatch):
    proc, spawn = process(monkeypatch, b"")
    device.fast_keys = True
    for _ in range(2):
        await device.input_key(device.host, 22)
    proc.stdin.write.assert_not_called()
    spawn.assert_awaited_once()
    assert device._shell.await_count == 2


async def test_session_never_crosses_devices(device, monkeypatch):
    proc, _ = process(monkeypatch, b"READY\n")
    await device.configure_keys(device.host, True)
    with pytest.raises(RuntimeError, match="changed"):
        await device.keys.send("192.168.10.4:5555", 26)
    proc.stdin.write.assert_not_called()
    await device.disconnect()
    assert not device.keys.ready
    proc.stdin.close.assert_called_once()


async def test_prepare_requires_opt_in_and_matching_target(device, monkeypatch):
    proc, spawn = process(monkeypatch, b"READY\n")
    assert not await device.warm_keys(device.host)
    device.fast_keys = True
    assert not await device.warm_keys("192.168.10.3")
    spawn.assert_not_awaited()
    assert await device.warm_keys(device.host)
    assert await device.warm_keys(device.host)
    spawn.assert_awaited_once()
    proc.stdin.write.assert_not_called()
    await device.keys.close()
