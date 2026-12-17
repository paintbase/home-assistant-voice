"""Fast English responses and Smart Listening decisions, with no network I/O."""

import re
from dataclasses import dataclass
from datetime import datetime
from random import SystemRandom
from time import monotonic
from zoneinfo import ZoneInfo

from wyoming.handle import Handled
from wyoming.intent import Entity, Intent

INVITES = (
    "Anything else I can help with?",
    "What else can I do for you?",
    "Need anything else?",
    "Is there something else you'd like me to do?",
    "Anything more for now?",
    "Can I help with anything else?",
)
CLOSINGS = (
    "No problem. I'll be here when you need me.",
    "No worries. Have a good one!",
    "Any time. Just call if you need me.",
    "All good. Talk to you later.",
)


def phrases(options):
    """Use every phrase before reshuffling. Avoid repeats across the boundary."""
    rng = SystemRandom()
    previous = None
    while True:
        choices = list(options)
        rng.shuffle(choices)
        if choices[0] == previous and len(choices) > 1:
            choices[0], choices[1] = choices[1], choices[0]
        yield from choices
        previous = choices[-1]


ZONES = {
    "china": "Asia/Shanghai",
    "beijing": "Asia/Shanghai",
    "shanghai": "Asia/Shanghai",
    "hong kong": "Asia/Hong_Kong",
    "japan": "Asia/Tokyo",
    "tokyo": "Asia/Tokyo",
    "singapore": "Asia/Singapore",
    "india": "Asia/Kolkata",
    "bali": "Asia/Makassar",
    "brisbane": "Australia/Brisbane",
    "sydney": "Australia/Sydney",
    "melbourne": "Australia/Melbourne",
    "perth": "Australia/Perth",
    "adelaide": "Australia/Adelaide",
    "darwin": "Australia/Darwin",
    "new zealand": "Pacific/Auckland",
    "london": "Europe/London",
    "england": "Europe/London",
    "new york": "America/New_York",
    "los angeles": "America/Los_Angeles",
    "dubai": "Asia/Dubai",
}
NUMBERS = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
    "twenty",
]
NUMBER = r"(?:\d{1,6}|" + "|".join(NUMBERS) + ")"
SUM = re.compile(
    rf"(?:(?:what is|calculate|how much is) )?({NUMBER}) (plus|\+|minus|-|times|\*) ({NUMBER})"
)
CLOCK = re.compile(
    r"(?:(?:tell me )?(?:what time (?:is it|it is)|what is the (?:current )?time|the time|time)(?: (?:now|right now))?)(?: (?:over )?in ([a-z ]+?))?(?: now| right now)?"
)
STOP = re.compile(
    r"(?:stop(?: it| listening| talking)?|never ?mind|cancel|be quiet|quiet|shut up|that is enough)"
)
THANKS = r"(?:thanks(?: a lot| so much| very much)?|thank you(?: so much| very much)?|cheers|ta)"
DONE = re.compile(
    rf"(?:(?:yeah|yes|ok|okay|great|perfect|awesome|sweet|cool|alright) )?"
    rf"(?:(?:no|nope|nah|no need|nothing else|nothing more|all good|we are (?:all )?good|i am (?:all )?good|i am fine|"
    rf"that is (?:all|it|fine|everything)|that will do|goodbye|bye|good night|goodnight|{THANKS})"
    rf"(?: |$)){{1,5}}"
)
LIGHT = re.compile(
    r"(?:turn|switch|put) (?:(on|off) )?(?:all )?(?:the )?([a-z0-9 ]+?)(?: (on|off))?"
)
HOME = re.compile(
    r"(?:turn|switch|set|dim|open|close|lock|unlock|play|pause|resume|start|stop|cancel|adjust|increase|decrease|change|put|run|activate|deactivate|send|call|remind|add|remove|make|raise|lower|shut)\b"
)
QUESTION = re.compile(
    r"(?:what|how|where|which|when|why|who|tell me|is it|and in|how about|double that|what about)\b"
)


def clean(text):
    text = (
        text.lower()
        .replace("’", "'")
        .replace("what's", "what is")
        .replace("that's", "that is")
    )
    text = (
        text.replace("i'm", "i am")
        .replace("we're", "we are")
        .replace("that'll", "that will")
    )
    return " ".join(re.sub(r"[^a-z0-9+*'-]+", " ", text).split())


def without_politeness(text):
    return re.sub(
        r"^(?:and |please |(?:can|could|would|will) you (?:please )?){1,3}", "", text
    ).removesuffix(" please")


def signoff(text):
    if STOP.fullmatch(text):
        return "stop"
    if DONE.fullmatch(text):
        return "done"
    return None


def light_action(request, rooms):
    """Only issue explicit area-scoped light actions. Never guess a missing target."""
    match = LIGHT.fullmatch(request)
    if not match:
        return None
    before, target, after = match.groups()
    if bool(before) == bool(after):
        return None
    for room, label in rooms.items():
        if target in (
            f"{room} lights",
            f"{room} light",
            f"lights in the {room}",
            f"lights in {room}",
            f"light in the {room}",
        ):
            return (before or after), label
    return None


@dataclass
class Session:
    last: float = 0
    subject: str = ""
    result: int | None = None
    previous: tuple[str, str] | None = None


class Conversation:
    def __init__(self, names, rooms, model, clock=monotonic):
        self.names = {clean(n) for n in names if clean(n)}
        self.rooms = {clean(r): r.strip() for r in rooms if clean(r)}
        self.model = model
        self.clock = clock
        self.sessions = {}
        self.invites = phrases(INVITES)
        self.endings = phrases(CLOSINGS)

    def parse(self, text):
        words = clean(text).split()
        # A thank-you followed by another request is not a sign-off.
        prefix = re.match(rf"^{THANKS} (\w+) (.+)$", " ".join(words))
        if prefix and prefix[1] in self.names:
            words = [prefix[1], *prefix[2].split()]
        addressed = bool(set(words[:1] + words[-1:]) & self.names)
        if (
            len(words) > 1
            and words[0] in {"hi", "hey", "okay", "ok", "hello", "and"}
            and words[1] in self.names
        ):
            words.pop(0)
            addressed = True
        stripped = without_politeness(" ".join(w for w in words if w not in self.names))
        if signoff(stripped):
            return addressed or bool(self.names.intersection(words)), stripped
        if words and words[0] in self.names:
            words.pop(0)
        if words and words[-1] in self.names:
            words.pop()
        return addressed, without_politeness(" ".join(words))

    def decision(self, prompt):
        """Smart Listening 0.6.3 supplies the last spoken reply with each follow-up."""
        match = re.fullmatch(
            r'Transcript: "([^\n]*)"\n\nA smart speaker overheard .*', prompt, re.DOTALL
        )
        follow = re.fullmatch(
            r'Assistant said: "([^\n]*)"\nNew speech: "([^\n]*)"\n\nA voice assistant just replied .*',
            prompt,
            re.DOTALL,
        )
        if not (match or follow):
            return None  # e.g. the timer classifier
        if follow and follow[1].strip() in CLOSINGS:
            return "not"
        text = match[1] if match else follow[2]
        named, request = self.parse(text)
        if not request or clean(text) in {clean(s) for s in INVITES + CLOSINGS}:
            return "not" if follow else "no"
        if follow and clean(text) == clean(follow[1]):
            return "not"
        if match and not named:
            return "no"
        # Reject third-person talk and reported commands. Leave ambiguous cases to the local model.
        if re.match(
            r"(?:he|she|they|i|you) (?:said|asked|told|heard)|^(?:said|asked|told|tells|says)\b",
            request,
        ):
            return "not" if follow else "no"
        if (
            signoff(request)
            or SUM.fullmatch(request)
            or CLOCK.fullmatch(request)
            or light_action(request, self.rooms)
        ):
            return "followup" if follow else "yes"
        if named and (HOME.match(request) or QUESTION.match(request)):
            return "followup" if follow else "yes"
        if follow and (
            place_for(request) in ZONES
            or request in {"double that", "double it", "what is double that"}
        ):
            return "followup"
        return None

    def expire(self):
        now = self.clock()
        for key in list(self.sessions):
            if now - self.sessions[key].last > 60:
                del self.sessions[key]

    async def answer(self, text, key):
        self.expire()
        _, request = self.parse(text)
        if ending := signoff(request):
            self.sessions.pop(key, None)
            return Handled(
                text="" if ending == "stop" else next(self.endings),
                continue_conversation=False,
            )
        previous = self.sessions.get(key, Session())
        current = Session()
        if not request:
            return Handled(text="How can I help?", continue_conversation=False)
        if action := light_action(request, self.rooms):
            state, area = action
            self.sessions[key] = Session(last=self.clock())
            return Intent(
                name="HassTurnOn" if state == "on" else "HassTurnOff",
                entities=[Entity("domain", "light"), Entity("area", area)],
                text=f"Done. {next(self.invites)}",
            )
        if HOME.match(request):
            # Native Home Assistant is configured as the local backup. Never let a
            # chat model fabricate an acknowledgement or choose an entity.
            return None
        clock = CLOCK.fullmatch(request)
        if clock or (previous.subject == "time" and place_for(request) in ZONES):
            place = clock[1] if clock else place_for(request)
            if place and place not in ZONES:
                self.sessions[key] = Session(last=self.clock(), subject="time")
                return Handled(
                    text="Which city should I use for the time?",
                    continue_conversation=False,
                )
            now = (
                datetime.now(ZoneInfo(ZONES[place]))
                if place
                else datetime.now().astimezone()
            )
            where = f" in {place.title()}" if place else ""
            answer = f"It's {now.strftime('%I:%M %p').lstrip('0')}{where}."
            current.subject = "time"
        elif match := SUM.fullmatch(request):
            a, op, b = match.groups()
            x, y = (int(n) if n.isdecimal() else NUMBERS.index(n) for n in (a, b))
            current.result = (
                x + y
                if op in ("plus", "+")
                else x - y
                if op in ("minus", "-")
                else x * y
            )
            answer = f"That's {current.result}."
        elif previous.result is not None and request in (
            "double it",
            "double that",
            "what is double that",
        ):
            current.result = 2 * previous.result
            answer = f"That's {current.result}."
        else:
            answer = await self.model(text, previous.previous)
            if not answer:
                return None
        current.previous = (text, answer)
        current.last = self.clock()
        self.sessions[key] = current
        if not answer.endswith("?"):
            answer += " " + next(self.invites)
        # Speech detection is already running. Avoid the stock forced open-mic
        # run, which can pick up an external speaker or outlive the window.
        return Handled(text=answer, continue_conversation=False)


def place_for(request):
    return re.sub(r"^(?:what about|how about|and in|in|and) ", "", request)
