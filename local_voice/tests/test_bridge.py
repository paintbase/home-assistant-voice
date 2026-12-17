"""Loopback test with Smart Listening and Home Assistant's Wyoming client.

Uses the original agent logic. Only the actual device action and user interface
are mocked. The listeners use ephemeral loopback ports.
"""

import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from aiohttp import web
from wyoming.asr import Transcript
from wyoming.client import AsyncTcpClient

from local_voice.conversation import CLOSINGS, INVITES, Conversation
from local_voice.server import Service

pytest.importorskip("homeassistant")
import httpx2 as httpx
from homeassistant.components.wyoming.conversation import WyomingConversationEntity
from homeassistant.components.wyoming.data import WyomingService
from homeassistant.helpers import intent

UPSTREAM = Path(__file__).resolve().parents[2] / "upstream/smart-listening"
sys.path[:0] = [str(UPSTREAM), str(UPSTREAM / "tests")]
from custom_components.smart_listening import classifier
from test_followups import Room, slc


@pytest.mark.asyncio
async def test_bridge(monkeypatch):
    engine = Conversation(
        ["Nova", "Novah"],
        ["Study"],
        AsyncMock(return_value="General answer."),
        ac_rooms=["Study", "Den"],
    )
    engine.model.model = "fake"
    service = Service(engine, {"127.0.0.1"})
    runner = web.AppRunner(service.app())
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    try:
        async with (
            httpx.AsyncClient(trust_env=False) as client,
            await asyncio.start_server(service.wyoming, "127.0.0.1", 0) as server,
        ):
            port = server.sockets[0].getsockname()[1]
            remote = await WyomingService.create("127.0.0.1", port)
            assert remote.get_name() == "Local Voice"
            entity = WyomingConversationEntity(
                SimpleNamespace(entry_id="local"), remote
            )
            entity.hass = Mock()
            room = Room(monkeypatch)
            agent = room.agent
            agent._keep_listening = False
            agent._names = ("Nova", "Novah")
            agent._followup_seconds = 60
            agent._handle_timers = True
            agent._agent_health = lambda *args: None
            monkeypatch.setattr(classifier, "get_async_client", lambda _: client)
            agent._classifier = classifier.OpenAIClassifier(
                agent.hass, f"http://127.0.0.1:{runner.addresses[0][1]}/v1"
            )
            await agent._classifier.check()
            handler = AsyncMock(return_value=intent.IntentResponse(language="en"))
            monkeypatch.setattr(intent, "async_handle", handler)

            async def call(_agent_id, user_input):
                user_input.agent_id = "conversation.local_voice"
                async with AsyncTcpClient("127.0.0.1", port) as link:
                    await link.write_event(
                        Transcript(
                            user_input.text, context={"device_id": user_input.device_id}
                        ).event()
                    )
                    response, keep = await entity._async_process(
                        user_input, link, Mock(), intent.IntentResponse(language="en")
                    )
                return slc.conversation.ConversationResult(
                    response=response, conversation_id="c1", continue_conversation=keep
                ), None

            agent._call_agent = call
            agent._forward = slc.SmartListeningAgent._forward.__get__(agent)
            _, record = await room.say("Can you turn on the study lights?")
            assert not record["answer"]
            handler.assert_not_called()
            result, record = await room.say("Novah, can you turn on the study lights?")
            assert record["answer"] and slc._speech(result).endswith(INVITES)
            assert handler.await_count == 1
            name, slots = handler.await_args.args[2:4]
            assert name == "HassTurnOn"
            valid = intent.ServiceIntentHandler(
                name, "homeassistant", "turn_on"
            ).async_validate_slots(slots)
            assert (
                valid["domain"]["value"] == ["light"]
                and valid["area"]["value"] == "Study"
            )
            result, _ = await room.say("Nova, what time is it?")
            assert slc._speech(result).startswith("It's ")
            stamp, reply = agent._last_reply["dev"]
            agent._last_reply["dev"] = (stamp - 59, reply)
            result, record = await room.say("What time is it in China?")
            assert record["reason"] == "follow-up" and "in China." in slc._speech(
                result
            )
            result, _ = await room.say("No Novah all good.")
            assert slc._speech(result) in CLOSINGS and not result.continue_conversation
            _, record = await room.say("What time is it?")
            assert not record["answer"]
            result, _ = await room.say("Hey Nova, what's six plus seven?")
            assert "13" in slc._speech(result)
            stamp, reply = agent._last_reply["dev"]
            agent._last_reply["dev"] = (stamp - 61, reply)
            _, record = await room.say("Double that")
            assert not record["answer"]
            _, record = await room.say("Nova said to turn on the study lights.")
            assert not record["answer"]
            engine.model.assert_not_called()
            assert handler.await_count == 1
            # Exercise the real integration's timer prompt, parser and native intent.
            handler.reset_mock()
            result, record = await room.say("Nova, set a timer for five minutes.")
            assert record["answered_by"] == "timers"
            assert "five minutes" in slc._speech(result) or "5 minutes" in slc._speech(
                result
            )
            assert handler.await_count == 1
            assert handler.await_args.args[2] == intent.INTENT_START_TIMER
            assert handler.await_args.args[3] == {"minutes": {"value": 5}}
            result, _ = await room.say("Nova, please don't cancel my timer.")
            assert "leave the timer alone" in slc._speech(result)
            assert handler.await_count == 1
            assert (await agent._classifier.timer_action("wait a minute"))[
                "best"
            ] == "other"
            result, _ = await room.say("No, thanks heaps!")
            assert slc._speech(result) in CLOSINGS
            handler.reset_mock()
            result, record = await room.say(
                "Hey Novah, can you turn off the air conditioner?"
            )
            question = slc._speech(result)
            assert (
                record["answer"]
                and question == "Which air conditioner should I turn off, Study or Den?"
            )
            handler.assert_not_called()
            result, record = await room.say("The study, please.")
            assert record["reason"] == "follow-up" and slc._speech(result).endswith(
                INVITES
            )
            assert handler.await_count == 1
            name, slots = handler.await_args.args[2:4]
            assert name == "HassTurnOff"
            valid = intent.ServiceIntentHandler(
                name, "homeassistant", "turn_off"
            ).async_validate_slots(slots)
            assert valid["domain"]["value"] == ["climate"]
            assert valid["name"]["value"] == "Study Air Conditioner"
            engine.model.chat.assert_not_called()
    finally:
        await runner.cleanup()
