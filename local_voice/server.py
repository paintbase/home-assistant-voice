"""Wyoming conversation and Smart Listening classification on a trusted LAN."""

import argparse
import asyncio
import contextlib
import ipaddress
import json
import logging
import re
from uuid import uuid4

import aiohttp
from aiohttp import web
from wyoming.asr import Transcript
from wyoming.error import Error
from wyoming.event import async_read_event, async_write_event
from wyoming.info import Attribution, Describe, Info, IntentModel, IntentProgram

from .conversation import Conversation, clean

SOURCE = Attribution(
    "Home Assistant Voice", "https://github.com/paintbase/home-assistant-voice"
)
INFO = Info(
    intent=[
        IntentProgram(
            "Local Voice",
            SOURCE,
            True,
            "Local conversation for Smart Listening",
            "1.0",
            [
                IntentModel(
                    "Local Voice English",
                    SOURCE,
                    True,
                    None,
                    "1.0",
                    ["en", "en-AU", "en-US", "en-GB"],
                )
            ],
        )
    ]
)
SYSTEM = (
    "Answer in one or two short spoken English sentences. Do not offer more help or append a question. "
    "You have no tools, search or live data. Never claim to have performed an action or to know the state "
    "of a device. If asked to control a device, read its state or use live data, reply only UNSUPPORTED."
)


class LocalModel:
    def __init__(self, session, model, assistant_name=None):
        self.session = session
        self.model = model
        self.system = (
            f"Your name is {assistant_name}. {SYSTEM}" if assistant_name else SYSTEM
        )

    async def chat(self, messages, classification=False):
        options = {
            "temperature": 0 if classification else 0.3,
            "num_predict": 60 if classification else 100,
        }
        body = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "keep_alive": "30m",
            "options": options,
        }
        if classification:
            body["format"] = "json"
        try:
            async with self.session.post(
                "http://127.0.0.1:11434/api/chat", json=body, allow_redirects=False
            ) as response:
                response.raise_for_status()
                return (await response.json())["message"]["content"].strip()
        except (OSError, TimeoutError, aiohttp.ClientError, KeyError, ValueError):
            return None

    async def __call__(self, text, previous):
        messages = [{"role": "system", "content": self.system}]
        if previous:
            messages += [
                {"role": "user", "content": previous[0]},
                {"role": "assistant", "content": previous[1]},
            ]
        messages.append({"role": "user", "content": text})
        reply = await self.chat(messages)
        if not reply:
            return None
        # Enforce a single invitation even when the model adds a stock sign-off.
        reply = re.sub(
            r"(?i)\s*(?:is there anything else(?: i can (?:help (?:you )?with|do for you))?"
            r"|(?:can i help (?:you )?with |do you need )?anything else|what else can i do for you)\?\s*$",
            "",
            reply,
        ).strip()
        # Some models truncate the fallback marker or append an invitation.
        # Never read the marker aloud, even when wrapped in punctuation.
        if re.fullmatch(r"[\W_]*un[\W_]*support(?:ed)?[\W_]*", reply, re.IGNORECASE):
            return None
        return reply or None


class Service:
    def __init__(self, engine, allowed):
        self.engine = engine
        self.allowed = allowed

    async def classify(self, request):
        if request.remote not in self.allowed:
            raise web.HTTPForbidden()
        if request.method == "GET":
            return web.json_response(
                {
                    "object": "list",
                    "data": [{"id": self.engine.model.model, "object": "model"}],
                }
            )
        try:
            body = await request.json()
            messages = body["messages"]
            if (
                len(messages) != 2
                or [m["role"] for m in messages] != ["system", "user"]
                or not all(isinstance(m["content"], str) for m in messages)
                or not messages[0]["content"].startswith(
                    "You classify speech overheard by a smart speaker."
                )
            ):
                raise ValueError
            decision = self.engine.decision(messages[1]["content"])
        except (ValueError, KeyError, TypeError, AttributeError):
            raise web.HTTPBadRequest() from None
        if decision:
            content = json.dumps({"choice": decision, "confidence": 0.99})
        else:
            content = await self.engine.model.chat(messages, classification=True)
            if not content:
                raise web.HTTPServiceUnavailable()
        return web.json_response(
            {"choices": [{"message": {"role": "assistant", "content": content}}]}
        )

    def app(self):
        app = web.Application(client_max_size=32 * 1024)
        app.router.add_get("/v1/models", self.classify, allow_head=False)
        app.router.add_post("/v1/chat/completions", self.classify)
        return app

    async def wyoming(self, reader, writer):
        try:
            if writer.get_extra_info("peername")[0] not in self.allowed:
                return
            async with asyncio.timeout(15):
                event = await async_read_event(reader)
                if event is None:
                    return
                if Describe.is_type(event.type):
                    response = INFO
                elif Transcript.is_type(event.type):
                    transcript = Transcript.from_event(event)
                    if (
                        not isinstance(transcript.text, str)
                        or not 0 < len(transcript.text) <= 2048
                    ):
                        return
                    context = transcript.context or {}
                    key = (
                        context.get("device_id")
                        or context.get("satellite_id")
                        or context.get("conversation_id")
                    )
                    if not isinstance(key, str) or not key:
                        key = uuid4().hex
                    response = await self.engine.answer(transcript.text, key)
                    if response is None:
                        # Smart Listening retries UNKNOWN with its selected backup.
                        response = Error(
                            "Try the local Home Assistant agent.", code="unsupported"
                        )
                else:
                    return
                await async_write_event(response.event(), writer)
        except (
            ValueError,
            OSError,
            TimeoutError,
            KeyError,
            TypeError,
            AttributeError,
            asyncio.IncompleteReadError,
        ):
            pass
        finally:
            writer.close()
            with contextlib.suppress(OSError):
                await writer.wait_closed()


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bind", type=ipaddress.IPv4Address, default="127.0.0.1")
    parser.add_argument("--ha", type=ipaddress.IPv4Address, default="127.0.0.1")
    parser.add_argument("--names", required=True)
    parser.add_argument("--rooms", default="")
    parser.add_argument(
        "--ac-rooms",
        default="",
        help="Rooms with an exposed climate entity named '<room> Air Conditioner'",
    )
    parser.add_argument("--model", default="qwen2.5:7b")
    parser.add_argument("--wyoming-port", type=int, default=11436)
    parser.add_argument("--classifier-port", type=int, default=11437)
    args = parser.parse_args()
    if not all(a.is_private and not a.is_unspecified for a in (args.bind, args.ha)):
        parser.error("Use a single LAN or loopback address.")
    host = str(args.bind)
    logging.getLogger("aiohttp.server").setLevel(logging.CRITICAL)
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=9)) as session:
        names = [name.strip() for name in args.names.split(",") if clean(name)]
        if not names:
            parser.error("Provide at least one assistant name.")
        engine = Conversation(
            names,
            args.rooms.split(","),
            LocalModel(session, args.model, names[0]),
            ac_rooms=args.ac_rooms.split(","),
        )
        service = Service(engine, {host, str(args.ha)})
        runner = web.AppRunner(service.app(), access_log=None)
        await runner.setup()
        try:
            await web.TCPSite(runner, host, args.classifier_port).start()
            async with await asyncio.start_server(
                service.wyoming, host, args.wyoming_port, limit=32768
            ):
                while True:
                    await asyncio.sleep(1)
                    engine.expire()
        finally:
            await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
