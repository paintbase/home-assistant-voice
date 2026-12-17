"""No household, model, or cloud access needed for these checks."""

import itertools
from unittest.mock import AsyncMock

import pytest
from wyoming.intent import Intent

from local_voice.conversation import CLOSINGS, INVITES, Conversation


@pytest.fixture
def engine():
    return Conversation(
        ["Nova", "Novah"], ["Study"], AsyncMock(return_value="A general answer.")
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        "Thank you, Nova!",
        "Thanks so much Novah",
        "Cheers",
        "No, Nova, all good.",
        "No thanks",
        "Okay, that's it",
        "I’m all good, thank you.",
        "nope",
        "no that's all thanks",
        "Thank you very much Nova",
        "No, I'm fine.",
        "That'll do",
        "That's everything",
    ],
)
async def test_end(engine, text):
    await engine.answer("Nova what's six plus seven?", "desk")
    result = await engine.answer(text, "desk")
    assert result.text in CLOSINGS
    assert not result.continue_conversation and "desk" not in engine.sessions
    assert (
        engine.decision(
            f'Assistant said: "{result.text}"\nNew speech: "What time is it?"\n\nA voice assistant just replied ...'
        )
        == "not"
    )
    engine.model.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text", ["Never mind.", "Stop please", "Stop listening", "Nova, cancel."]
)
async def test_silent(engine, text):
    result = await engine.answer(text, "desk")
    assert not result.text and not result.continue_conversation


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        "Nova, can you please turn on the study lights?",
        "Hey Novah, turn the study lights on",
        "Thanks, Nova, could you switch on the lights in the study?",
    ],
)
async def test_explicit_area(engine, text):
    result = await engine.answer(text, "desk")
    assert isinstance(result, Intent) and result.name == "HassTurnOn"
    assert {e.name: e.value for e in result.entities} == {
        "domain": "light",
        "area": "Study",
    }
    assert result.text.endswith(INVITES)
    engine.model.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        "Don't turn on the study lights",
        "Turn on every light",
        "Turn on the study lights and unlock the door",
        "No don't stop",
        "Thanks, but what is carbon?",
        "Stop the music",
        "Is the study light on?",
    ],
)
async def test_no_false_confirmation_or_signoff(engine, text):
    result = await engine.answer(text, "desk")
    assert result is None or (
        not isinstance(result, Intent) and result.text not in CLOSINGS and result.text
    )


@pytest.mark.asyncio
async def test_window_rotation_and_isolation(engine):
    now = 0
    engine.clock = lambda: now
    replies = []
    for _ in range(2 * len(INVITES)):
        replies.append((await engine.answer("What's six plus seven?", "desk")).text)
    expected = {f"That's 13. {invite}" for invite in INVITES}
    assert set(replies[: len(INVITES)]) == set(replies[len(INVITES) :]) == expected
    assert all(a != b for a, b in itertools.pairwise(replies))
    now = 59
    assert "26" in (await engine.answer("Double that.", "desk")).text
    assert "26" not in (await engine.answer("Double that.", "other")).text
    now += 61
    engine.expire()
    assert not engine.sessions
    assert "52" not in (await engine.answer("Double that.", "desk")).text


@pytest.mark.asyncio
async def test_time_followup(engine):
    await engine.answer("Nova, what's the time?", "desk")
    assert (
        "in China." in (await engine.answer("What time is it in China?", "desk")).text
    )
    assert "in Beijing." in (await engine.answer("And in Beijing?", "desk")).text
    engine.model.assert_not_called()
