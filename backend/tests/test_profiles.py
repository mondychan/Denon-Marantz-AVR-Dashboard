import asyncio
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

from androidtv.adb_client import AndroidTvAdbClient, AdbError
from androidtv.registry import registry
from main import app


@pytest.mark.asyncio
async def test_two_independent_browsers(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "path", tmp_path / "devices.json")
    async with AsyncClient(transport=ASGITransport(app=app),base_url="http://test") as api:
        ids = []
        for n in (1, 2):
            r = await api.post("/api/v1/androidtv/profiles", json={"name": f"Room {n}"})
            key = r.json()["id"]
            ids.append(key)
            tv = registry.devices[key].android_tv
            tv.host = f"192.168.10.{n}"
            tv.connected = True
            tv.send_key = AsyncMock()

        async def send(key, target):
            return await api.post("/api/v1/androidtv/key", headers={"X-TV-Profile": key},
                                  json={"mode": "auto", "target": target, "key": "BACK"})

        one, two = (registry.devices[key].android_tv for key in ids)
        assert one.certfile != two.certfile
        results = await asyncio.gather(send(ids[0], one.host), send(ids[1], two.host))
        assert all(r.status_code == 200 for r in results)
        assert (await send(ids[0], two.host)).status_code == 409
        for key in ids:
            tv = registry.devices[key].android_tv
            tv.send_key.assert_awaited_once_with("BACK", target=tv.host)
            assert (await api.delete("/api/v1/androidtv/profiles/"+key)).status_code == 200
            assert (await send(key, one.host)).status_code == 409


@pytest.mark.asyncio
async def test_changed_identity_blocks_key(tmp_path):
    adb = AndroidTvAdbClient(enabled=True, storage_dir=str(tmp_path))
    adb.host = "192.168.10.5"
    adb.serial = adb.host+":5555"
    adb._adb = AsyncMock(side_effect=["00112233", "device", "44556677"])
    adb._shell = AsyncMock()
    assert await adb.verify_identity(adb.serial)
    with pytest.raises(AdbError):
        await adb.input_key(adb.host, 23)
    adb._shell.assert_not_awaited()
