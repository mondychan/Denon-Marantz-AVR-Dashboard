import asyncio
import json
from unittest.mock import call

import pytest

from denon import telnet_client as protocol
from state import Outbox


@pytest.mark.asyncio
async def test_relative_commands_remain_ordered(telnet_client):
    client=telnet_client
    commands=["MV35","MV36","Z240","Z241","MV38","MVUP","MVUP"]
    async with client._send_lock:
        requests=[asyncio.create_task(client.send(cmd)) for cmd in commands]
        await asyncio.sleep(0)
    await asyncio.gather(*requests)
    assert client._writer.write.call_args_list==[call((cmd+"\r").encode()) for cmd in ["Z241","MV38","MVUP","MVUP"]]


@pytest.mark.asyncio
async def test_ack_survives_replaced_state():
    queue=Outbox()
    for i in range(32):
        await queue.report({"id":i})
        if queue.full():
            queue.get_nowait()
        queue.put_nowait(str(i))
    assert [json.loads(await queue.get())["id"] for _ in range(32)]==list(range(32))
    assert await queue.get()=="31"


@pytest.mark.asyncio
async def test_recover_twenty_silent_connections(monkeypatch):
    monkeypatch.setattr(protocol,"retry_delay",lambda _:0.01)
    monkeypatch.setattr(protocol,"TELNET_HEARTBEAT_INTERVAL",0.08)
    monkeypatch.setattr(protocol,"QUERY_COMMANDS",[])
    monkeypatch.setattr(protocol,"COMMAND_INTERVAL",0)
    attempts=0
    closed=asyncio.Event()

    async def handle(reader,writer):
        nonlocal attempts
        attempts+=1
        number=attempts
        try:
            while await reader.read(1024):
                if number>20:
                    writer.write(b"ZMOFF\rMV36\r")
                    await writer.drain()
        finally:
            writer.close()
            if number>20:
                closed.set()

    server=await asyncio.start_server(handle,"127.0.0.1",0)
    port=server.sockets[0].getsockname()[1]
    server.close()
    await server.wait_closed()
    client=protocol.DenonTelnetClient("127.0.0.1",port)
    with pytest.raises(OSError):
        await client.connect()
    server=await asyncio.start_server(handle,"127.0.0.1",port)
    async with server:
        try:
            async with asyncio.timeout(12):
                while client.state["volume"]!=36:
                    await asyncio.sleep(.02)
            assert client.connected and client.reconnects==21
            tasks=[t.get_coro().__name__ for t in asyncio.all_tasks() if t.get_coro()]
            for name in ("_listen","_heartbeat","_feedback_poll"):
                assert tasks.count(name)==1
        finally:
            await client.disconnect()
        await asyncio.wait_for(closed.wait(),2)


@pytest.mark.asyncio
async def test_heos_event_and_control_while_catalog_is_slow():
    from denon.heos_client import HeosClient
    waiting=asyncio.Event()
    release=asyncio.Event()
    async def handle(reader,writer):
        try:
            cmd=await reader.readline()
            if b"register_for_change_events" in cmd:
                writer.write(b'{"heos":{"command":"system/register_for_change_events","result":"success"}}\n')
                writer.write(b'{"heos":{"command":"event/player_state_changed"}}\n')
            elif b"browse/browse" in cmd:
                waiting.set()
                await release.wait()
                writer.write(b'{"heos":{"command":"browse/browse","result":"success"},"payload":[{"mid":"1"}]}\n')
            elif b"get_play_state" in cmd:
                writer.write(b'{"heos":{"command":"player/get_play_state","result":"success","message":"state=play"}}\n')
            await writer.drain()
            await reader.read()
        finally:
            writer.close()
    server=await asyncio.start_server(handle,"127.0.0.1",0)
    client=HeosClient("127.0.0.1",server.sockets[0].getsockname()[1])
    client._pid=12
    async with server:
        watcher=asyncio.create_task(client.watch_events())
        browse=asyncio.create_task(client.browse_source(3))
        try:
            await asyncio.wait_for(waiting.wait(),2)
            await asyncio.wait_for(client.changed.wait(),2)
            assert client.events_available
            assert await asyncio.wait_for(client.get_play_state(),1)=="play"
            release.set()
            assert (await browse)["items"]==[{"mid":"1"}]
        finally:
            release.set()
            watcher.cancel()
            await asyncio.gather(watcher,browse,return_exceptions=True)
            await client.disconnect()
