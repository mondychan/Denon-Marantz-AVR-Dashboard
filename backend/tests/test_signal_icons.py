import asyncio
import base64
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from defusedxml.ElementTree import fromstring
from fastapi import HTTPException

from androidtv import icons
from denon import info


def test_game_signal():
    data = info.decode("live", fromstring("""<Information>
    <Audio><SoundMode>DTS + DSur</SoundMode><InputSignal>DTS</InputSignal>
    <SampleRate>48 kHz</SampleRate><Format>3/2/.1</Format></Audio>
    <Video><HDMISignalInfo><Resolution>4K60 -&gt; 4K60</Resolution>
    <HDR> ---  -&gt;  --- </HDR><ColorSpace>RGB -&gt; RGB</ColorSpace>
    <PixelDepth>8bits -&gt; 8bits</PixelDepth><ALLM>1</ALLM></HDMISignalInfo>
    <HDMIMonitor1><HDR>HDR10/Dolby Vision/HLG</HDR></HDMIMonitor1>
    <HDMIMonitor2><Interface>---</Interface></HDMIMonitor2></Video></Information>"""))
    assert data["paths"] == {"Resolution": ["4K60"]*2, "PixelDepth": ["8bits"]*2, "ColorSpace": ["RGB"]*2}
    assert data["outputs"] is None
    assert data["monitor"]["HDR"].startswith("HDR10") and not data["monitor2"]


def test_only_explicit_outputs():
    assert info.decode("live", fromstring("""<Data><Audio><ActiveSpeakers>
    <FL>ON</FL><FR>ON</FR><SW1>1</SW1><C>OFF</C><SL display="1">ON</SL>
    </ActiveSpeakers></Audio></Data>"""))["outputs"] == ["FL","FR","SW"]


def test_signal_scope(monkeypatch):
    state = {"power": False, "source": "GAME"}
    telnet = SimpleNamespace(connected=True, host="192.168.10.5", state=state)
    monkeypatch.setattr(info, "app_state", SimpleNamespace(telnet=telnet))
    monkeypatch.setattr(info, "_live", {})
    read = AsyncMock(side_effect=[{}, {}, {}])
    monkeypatch.setattr(info, "read", read)

    async def run():
        assert (await info.live_signal())["standby"]
        state["power"] = True
        assert (await info.live_signal())["source"] == "GAME"
        await info.live_signal()
        assert read.await_count == 1
        state["source"] = "BD"
        assert (await info.live_signal())["source"] == "BD"
        telnet.host = "192.168.10.6"
        assert (await info.live_signal())["host"] == telnet.host
        def switch(*args):
            telnet.host = "192.168.10.7"
            return {}
        state["source"] = "TV"
        read.side_effect = switch
        with pytest.raises(HTTPException) as exc:
            await info.live_signal()
        assert exc.value.status_code == 409
    asyncio.run(run())


def test_icon_cache(monkeypatch, tmp_path):
    jar = tmp_path / "icons.jar"
    jar.touch()
    monkeypatch.setattr(icons, "JAR", jar)
    raw = b"\x89PNG\r\n\x1a\n" + bytes(8) + (96).to_bytes(4, "big")*2
    data = base64.b64encode(raw).decode()
    adb = SimpleNamespace(serial="box", host="tv", _observed="device",
                          _adb=AsyncMock(side_effect=["", "com.app "+data+"\nother.app "+data, ""]))
    cache = icons.IconCache()

    async def run():
        for _ in range(2):
            assert await cache.get(adb,"tv",["com.app"]) == {"com.app":"data:image/png;base64,"+data}
        assert adb._adb.await_count == 3
        with pytest.raises(ValueError):
            await cache.get(adb,"tv",["com.bad;"])
        with pytest.raises(RuntimeError):
            await cache.get(adb,"other",["com.app"])
        adb.serial = "other"
        adb._adb.side_effect = ["", "com.app invalid", ""]
        assert not await cache.get(adb,"tv",["com.app"])
    asyncio.run(run())
