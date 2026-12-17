"""Fast English responses and Smart Listening decisions, with no network I/O."""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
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
DOUBLE = re.compile(r"(?:(?:what is|you) )?double (?:that|it)(?: for me)?")
PREVIOUS_SUM = re.compile(r"^That['’]s -?\d+\.(?: |$)")
IDENTITY = re.compile(
    r"(?:what is your name|who are you|tell me your name|what (?:do|should|can) i call you|"
    r"what are you called|remind me (?:of )?your name)"
)
CLOCK = re.compile(
    # Whisper occasionally transcribes Australian "is it" as "is age".
    # Allow that only in a complete time question, never in a control command.
    r"(?:tell me )?(?:what time (?:is (?:it|age)|it is)|what is (?:the )?(?:current )?time|the time|time)"
    r"(?: (?:now|right now))?(?: (?:over )?in ([a-z ]+?))?(?: now| right now)?"
)
DATE = re.compile(
    r"(?:tell me )?(?:what (?:day|date)(?: (?:is it|is|will it be))?|"
    r"what is (?:the |today's )?(?:date|day)|the date|today's date)(?: (today|tomorrow|yesterday))?"
)
RELATIVE_DAY = re.compile(
    r"(?:(?:how about|what about|and) )?(today|tomorrow|yesterday)"
)
STOP = re.compile(
    r"(?:stop(?: it| listening| talking)?|never ?mind|cancel|be quiet|quiet|shut up|"
    r"that is enough|i (?:wasn't|was not) talking to you)(?: now)?"
)
THANKS = (
    r"(?:(?:thanks|thank you)(?: a lot| heaps| so much| very much| a bunch| for (?:that|your help|the help))?"
    r"|cheers|ta|(?:i )?(?:really )?appreciate (?:it|that|your help))"
)
DONE = re.compile(
    r"(?:(?:yeah|yes|ok|okay|great|perfect|awesome|sweet|cool|alright|oh) ){0,2}"
    r"(?:(?:no|nope|nah|no need|nothing else|nothing more|all good|all done|no more|"
    r"(?:i am|we are) (?:all )?(?:good|right|fine|done|sorted|okay|ok)|"
    r"that is (?:all(?: good| i need)?|it|fine|everything|perfect|enough)|"
    r"that (?:will|should) (?:do(?: it)?|be (?:all|it))|not (?:now|right now|today)|"
    r"i (?:don't|do not) need anything else|goodbye|bye|good night|goodnight|"
    rf"{THANKS})(?: for now| for today)?(?: mate)?(?: |$)){{1,5}}"
)
POWER = re.compile(
    r"(?:turn|switch|put) (?:(on|off) )?(?:all )?(?:the )?([a-z0-9 ]+?)(?: (on|off))?"
)
HOME = re.compile(
    r"(?:turn|switch|set|dim|open|close|lock|unlock|play|pause|resume|start|stop|cancel|adjust|increase|decrease|change|put|run|activate|deactivate|send|call|remind|add|remove|make|raise|lower|shut)\b"
)
QUESTION = re.compile(
    r"(?:what|how|where|which|when|why|who|tell me|is it|and in|how about|double that|what about)\b"
)
TIMER_DURATION = rf"(?:{NUMBER}|a|an|thirty|forty|fifty|sixty|ninety)[ -](?:hours?|minutes?|seconds?)"
TIMER_TARGET = r"(?:(?:a|the|my) )?timer"
TIMER_COMMANDS = {
    "start": re.compile(
        rf"(?:(?:set|start) (?:a |an )?)?(?:timer for {TIMER_DURATION}|{TIMER_DURATION} timer)"
    ),
    "pause": re.compile(rf"pause {TIMER_TARGET}"),
    "resume": re.compile(rf"(?:resume|unpause) {TIMER_TARGET}"),
    "cancel": re.compile(rf"(?:stop|cancel|delete) {TIMER_TARGET}"),
    "add": re.compile(rf"add {TIMER_DURATION} to {TIMER_TARGET}"),
    "remove": re.compile(
        rf"(?:take|remove) {TIMER_DURATION} (?:off|from) {TIMER_TARGET}"
    ),
    "status": re.compile(
        rf"(?:how much time|how long)(?: is)? left on {TIMER_TARGET}|what is {TIMER_TARGET} at"
    ),
}
TIMER_NEGATION = re.compile(r"\b(?:don't|dont|do not|never|not|shouldn't|should not)\b")
NEGATIVE_TIMER_REQUEST = re.compile(
    r"(?:don't|dont|do not|never) (?:cancel|stop|pause|resume|start|set|delete|change) (?:.+ )?timers?"
)


def timer_action(request):
    """Classify only clear timer phrases. Smart Listening owns duration and execution."""
    if TIMER_NEGATION.search(request) or re.fullmatch(
        r"(?:wait (?:a|one) (?:minute|second)|what is (?:a|an) timer|how long is (?:a|an) \w+)",
        request,
    ):
        return "other"
    return next(
        (action for action, rule in TIMER_COMMANDS.items() if rule.fullmatch(request)),
        None,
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


def explicit_request(text, rooms):
    """Short, unambiguous requests that don't need an extra model round trip."""
    return (
        signoff(text)
        or SUM.fullmatch(text)
        or IDENTITY.fullmatch(text)
        or CLOCK.fullmatch(text)
        or DATE.fullmatch(text)
        or light_action(text, rooms)
    )


AC_NAMES = (
    "air conditioner",
    "air-conditioner",
    "air conditioning",
    "air con",
    "air-con",
    "aircon",
    "ac",
    "a c",
)


def ac_action(request, rooms):
    """Match only a complete on/off request for one configured air conditioner."""
    match = POWER.fullmatch(request)
    if not rooms or not match:
        return None
    before, target, after = match.groups()
    if bool(before) == bool(after) or " all " in request:
        return None
    for noun in AC_NAMES:
        if target == noun:
            return before or after, None
        for room, label in rooms.items():
            if target in (
                f"{room} {noun}",
                f"{noun} in the {room}",
                f"{noun} in {room}",
            ):
                return before or after, label
    return None


def light_action(request, rooms):
    """Only issue explicit area-scoped light actions. Never guess a missing target."""
    match = POWER.fullmatch(request)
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
    pending_ac: str | None = None


class Conversation:
    def __init__(self, names, rooms, model, clock=monotonic, *, ac_rooms=()):
        names = [n.strip() for n in names if clean(n)]
        if not names:
            raise ValueError("Provide at least one assistant name.")
        self.display_name = names[0]
        self.names = {clean(n) for n in names}
        self.rooms = {clean(r): r.strip() for r in rooms if clean(r)}
        self.ac_rooms = {clean(r): r.strip() for r in ac_rooms if clean(r)}
        self.model = model
        self.clock = clock
        self.sessions = {}
        self.invites = phrases(INVITES)
        self.endings = phrases(CLOSINGS)

    def parse(self, text):
        words = clean(text).split()
        # Speech recognition can join background speech and a new greeting.
        # Never use a trailing greeting to authorise the preceding sentence.
        last = clean(re.split(r"[.?!]+\s+", text.strip())[-1]).split()
        if (
            len(last) == 2
            and last[0] in {"hi", "hello", "hey"}
            and last[1] in self.names
        ):
            return True, "hello"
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
        # Strip thanks only when followed by an actual request. Never turn a
        # fragment like "thanks for turning on..." into a device command.
        prefix = re.match(rf"^{THANKS} (.+)$", " ".join(words))
        if prefix:
            words = prefix[1].split()
            addressed |= words[0] in self.names
        if words and words[0] in self.names:
            words.pop(0)
        if words and words[-1] in self.names:
            words.pop()
        request = re.sub(rf"^{THANKS} ", "", " ".join(words))
        return addressed, without_politeness(request)

    def ac_prompt(self, state):
        rooms = list(self.ac_rooms.values())
        choices = (
            f"{', '.join(rooms[:-1])} or {rooms[-1]}" if len(rooms) > 1 else rooms[0]
        )
        return f"Which air conditioner should I turn {state}, {choices}?"

    def ac_room(self, request):
        return self.ac_rooms.get(request.removeprefix("in ").removeprefix("the "))

    def decision(self, prompt):
        """Smart Listening 0.6.3 supplies the last spoken reply with each follow-up."""
        timer = re.fullmatch(
            r'Request: "([^\n]*)"\n\nA voice assistant in a family home was asked the request below\..*',
            prompt,
            re.DOTALL,
        )
        if timer:
            return timer_action(without_politeness(clean(timer[1])))
        match = re.fullmatch(
            r'Transcript: "([^\n]*)"\n\nA smart speaker overheard .*', prompt, re.DOTALL
        )
        follow = re.fullmatch(
            r'Assistant said: "([^\n]*)"\nNew speech: "([^\n]*)"\n\nA voice assistant just replied .*',
            prompt,
            re.DOTALL,
        )
        if not (match or follow):
            return None
        if follow and follow[1].strip() in CLOSINGS:
            return "not"
        text = match[1] if match else follow[2]
        named, request = self.parse(text)
        if (
            not request
            or (named and request == "i am")
            or clean(text) in {clean(s) for s in INVITES + CLOSINGS}
        ):
            return "not" if follow else "no"
        if follow and clean(text) == clean(follow[1]):
            return "not"
        if follow and not named and request in {"that", "it"}:
            # A clipped pronoun doesn't say what operation the speaker wants.
            return "followup" if PREVIOUS_SUM.match(follow[1]) else "not"
        if (
            follow
            and not named
            and re.fullmatch(r"\s*\w+(?:,\s*\w+){2,}[.!]?\s*", text)
            and not signoff(request)
        ):
            # An unrelated list of words is not a request.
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
            explicit_request(request, self.rooms)
            or (named and request == "hello")
            or ac_action(request, self.ac_rooms)
            or timer_action(request) in TIMER_COMMANDS
            or NEGATIVE_TIMER_REQUEST.fullmatch(request)
        ):
            return "followup" if follow else "yes"
        if named and (HOME.match(request) or QUESTION.match(request)):
            return "followup" if follow else "yes"
        if follow and (
            place_for(request) in ZONES
            or (
                self.ac_room(request)
                and follow[1] in (self.ac_prompt("on"), self.ac_prompt("off"))
            )
            or (
                RELATIVE_DAY.fullmatch(request)
                and re.search(
                    r"\b(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b",
                    follow[1],
                )
            )
            or DOUBLE.fullmatch(request)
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
        if not request or request == "hello":
            self.sessions.pop(key, None)
            return Handled(text="How can I help?", continue_conversation=False)
        ac = ac_action(request, self.ac_rooms)
        if previous.pending_ac and (selected := self.ac_room(request)):
            ac = previous.pending_ac, selected
        # Do not carry a pending action through unrelated or unsupported speech.
        previous.pending_ac = None
        if ac:
            state, room = ac
            if not room:
                self.sessions[key] = Session(last=self.clock(), pending_ac=state)
                return Handled(text=self.ac_prompt(state), continue_conversation=False)
            self.sessions[key] = Session(last=self.clock())
            return Intent(
                name="HassTurnOn" if state == "on" else "HassTurnOff",
                entities=[
                    Entity("domain", "climate"),
                    Entity("name", f"{room} Air Conditioner"),
                ],
                text=f"Done. {next(self.invites)}",
            )
        if action := light_action(request, self.rooms):
            state, area = action
            self.sessions[key] = Session(last=self.clock())
            return Intent(
                name="HassTurnOn" if state == "on" else "HassTurnOff",
                entities=[Entity("domain", "light"), Entity("area", area)],
                text=f"Done. {next(self.invites)}",
            )
        leave_timer = bool(
            re.search(r"\btimers?\b", request) and TIMER_NEGATION.search(request)
        )
        if HOME.match(request) and not leave_timer:
            # Native Home Assistant is configured as the local backup. Never let a
            # chat model fabricate an acknowledgement or choose an entity.
            return None
        clock = CLOCK.fullmatch(request)
        date = DATE.fullmatch(request)
        if not date and previous.subject == "date":
            date = RELATIVE_DAY.fullmatch(request)
        if IDENTITY.fullmatch(request):
            answer = f"I'm {self.display_name}."
        elif leave_timer:
            # Keep a negative instruction away from both the model and backup.
            answer = "Okay, I'll leave the timer alone."
        elif date:
            offset = {"tomorrow": 1, "yesterday": -1}.get(date[1], 0)
            day = datetime.now().astimezone().date() + timedelta(days=offset)
            prefix = {-1: "Yesterday was", 0: "It's", 1: "Tomorrow is"}[offset]
            answer = f"{prefix} {day:%A}, {day.day} {day:%B}."
            current.subject = "date"
        elif clock or (previous.subject == "time" and place_for(request) in ZONES):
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
        elif previous.result is not None and request in {"that", "it"}:
            # Keep the last number for a retry without extending its lifetime.
            return Handled(
                text=f"I only heard '{request}'. Could you repeat the question?",
                continue_conversation=False,
            )
        elif previous.result is not None and DOUBLE.fullmatch(request):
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
