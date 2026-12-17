"""No household, model, or cloud access needed for these checks."""

import itertools
from unittest.mock import AsyncMock

import pytest
from wyoming.intent import Intent

from local_voice.conversation import CLOSINGS, INVITES, Conversation, timer_action


@pytest.mark.parametrize(
    ("text", "action"),
    [
        ("start a 30 second timer", "start"),
        ("set a timer for five minutes", "start"),
        ("pause the timer", "pause"),
        ("resume my timer", "resume"),
        ("add two minutes to my timer", "add"),
        ("take five minutes off the timer", "remove"),
        ("cancel my timer", "cancel"),
        ("how much time is left on my timer", "status"),
        ("don't cancel my timer", "other"),
        ("do not pause my timers", "other"),
        ("wait a minute", "other"),
        ("what is a timer", "other"),
        ("how long is a day", "other"),
        ("tell me when the pasta timer goes off", None),
        ("set a pasta timer for ten minutes", None),
        ("i said cancel my timer yesterday", None),
        ("remind me in five minutes", None),
    ],
)
def test_timer_classifier(text, action):
    assert timer_action(text) == action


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
        "That's all for now thanks",
        "No, Nova, that's all good.",
        "I'm right thanks.",
        "Nah, all good mate.",
        "Thanks heaps!",
        "Thanks, Nova. That’ll be all.",
        "Thank you, Novah, appreciate it.",
        "Thank you so much, that's perfect.",
        "No thanks, I’m sorted.",
        "No, not right now, cheers.",
        "Thanks for your help Nova.",
        "I don't need anything else.",
    ],
)
async def test_end(engine, text):
    prompt = f'Assistant said: "Done. Anything else?"\nNew speech: "{text}"\n\nA voice assistant just replied ...'
    assert engine.decision(prompt) == "followup"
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
async def test_clipped_arithmetic_followup(engine):
    now = 1
    engine.clock = lambda: now

    def decide(last, text):
        return engine.decision(
            f'Assistant said: "{last}"\nNew speech: "{text}"\n\nA voice assistant just replied ...'
        )

    first = await engine.answer("Nova, what's six plus seven?", "desk")
    assert decide(first.text, "That.") == "followup"
    assert decide("Done. Anything else?", "that") == "not"
    assert decide(first.text, "Apple, banana, carrot.") == "not"
    assert decide(first.text, "No, thanks, mate.") == "followup"
    now += 15
    retry = await engine.answer("That.", "desk")
    assert "repeat" in retry.text and "26" not in retry.text
    assert engine.sessions["desk"].last == 1
    assert decide(retry.text, "That.") == "not"
    assert decide(retry.text, "Can you double that please?") == "followup"
    answer = await engine.answer("You double that please.", "desk")
    assert answer.text.startswith("That's 26.")
    assert (await engine.answer("All good.", "desk")).text in CLOSINGS
    engine.model.assert_not_called()


@pytest.mark.asyncio
async def test_time_followup(engine):
    await engine.answer("Nova, what's the time?", "desk")
    assert ":" in (await engine.answer("Nova, what time is age?", "desk")).text
    assert (
        "in China." in (await engine.answer("What time is it in China?", "desk")).text
    )
    assert "in Beijing." in (await engine.answer("And in Beijing?", "desk")).text
    engine.model.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        "Thanks, can you tell me the time?",
        "Thanks Nova, what is the time?",
        "Nova, thank you. What time is it?",
        "Thank you so much, what's the time now?",
    ],
)
async def test_gratitude_before_a_second_request(engine, text):
    assert (await engine.answer(text, "desk")).text.startswith("It's ")
    engine.model.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("word", ["date", "day"])
async def test_date_followup(engine, word):
    today = await engine.answer(f"Nova, what's the {word} today?", "desk")
    assert today.text.startswith("It's ")
    assert (
        engine.decision(
            f'Assistant said: "{today.text}"\nNew speech: "What about tomorrow?"\n\nA voice assistant just replied ...'
        )
        == "followup"
    )
    assert (await engine.answer("What about tomorrow?", "desk")).text.startswith(
        "Tomorrow is "
    )
    engine.model.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    ["Nova, what's your name?", "Novah, who are you?", "What should I call you, Nova?"],
)
async def test_primary_name(engine, text):
    assert (
        engine.decision(f'Transcript: "{text}"\n\nA smart speaker overheard ...')
        == "yes"
    )
    result = await engine.answer(text, "desk")
    assert result.text.startswith("I'm Nova.")
    assert (
        engine.decision('Transcript: "I’m Novah."\n\nA smart speaker overheard ...')
        == "no"
    )
    engine.model.assert_not_called()


@pytest.mark.asyncio
async def test_greeting_after_other_speech(engine):
    text = "What was that sound? Hi Nova."
    assert (
        engine.decision(f'Transcript: "{text}"\n\nA smart speaker overheard ...')
        == "yes"
    )
    assert (await engine.answer(text, "desk")).text == "How can I help?"
    assert (
        await engine.answer("Turn off the study lights. Hello Novah.", "desk")
    ).text == "How can I help?"
    engine.model.assert_not_called()


@pytest.mark.asyncio
async def test_ac_selection_scope_and_expiry():
    now = 0
    engine = Conversation(
        ["Nova"],
        [],
        AsyncMock(return_value="No action."),
        lambda: now,
        ac_rooms=["Study", "Den"],
    )
    direct = await engine.answer("Nova turn the den air con on", "desk")
    assert (
        direct.name == "HassTurnOn"
        and direct.entities[1].value == "Den Air Conditioner"
    )
    for text in (
        "Stop",
        "All good",
        "Never mind",
        "What time is it?",
        "Something else",
        "Turn off the lights",
    ):
        q = await engine.answer("Nova, turn off the AC", "desk")
        assert q.text.endswith("Study or Den?")
        assert not isinstance(await engine.answer("Study", "other"), Intent)
        await engine.answer(text, "desk")
        assert not isinstance(await engine.answer("Study", "desk"), Intent)
    await engine.answer("Nova turn on the aircon", "desk")
    now = 61
    assert not isinstance(await engine.answer("Den", "desk"), Intent)
    for text in (
        "Don't turn off the AC",
        "Turn off all air conditioners",
        "Switch the den AC off and lock the door",
        "Turn off the lounge AC",
        "Turn on the AC off",
    ):
        assert not isinstance(await engine.answer(text, "desk"), Intent)


@pytest.mark.asyncio
async def test_model_response_is_spoken_once(engine):
    from local_voice.server import LocalModel

    engine.model = LocalModel(None, "test", "Nova")
    engine.model.chat = AsyncMock(
        side_effect=[
            "UN SUPPORTED",
            "Unsupported.",
            "Unsupport.",
            "UN_SUPPORT! Anything else?",
            "Paris. Is there anything else I can help you with?",
        ]
    )
    assert await engine.answer("What is my thermostat set to?", "desk") is None
    assert await engine.answer("Is it raining?", "desk") is None
    assert await engine.answer("What is the weather?", "desk") is None
    assert await engine.answer("Is the door shut?", "desk") is None
    answer = await engine.answer("What's the capital of France?", "desk")
    assert engine.model.chat.await_args.args[0][0]["content"].startswith(
        "Your name is Nova."
    )
    assert answer.text.startswith("Paris. ") and answer.text.count("?") == 1
