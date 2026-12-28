"""The greetings and the basic questions that code answers with a fixed text, and no router.

Only a question that holds nothing else counts: "Good morning, what is the rating on ZZRL?" goes
to the router. The router still types the small talk that no pattern here knows.
"""

import re

from app import texts

_GREETING = re.compile(
    r"(?:(?P<day>good (?:morning|afternoon|evening|day))|hi|hiya|hello|hey|greetings|namaste)"
    r"(?: (?:there|all|team|everyone|assistant))?\b"
)
_YOU_CAN = r"(?:(?:can|could|would|will) you )?(?:please )?"
_SOME = r"(?:a few|a couple of|few|some|any|\d|two|three|four|five)"
_REPLIES = {
    key: re.compile(pattern)
    for key, pattern in {
        "reply.how_are_you": r"how are you(?: doing)?(?: today)?|how(?:s| is) it going|whats up",
        "reply.who_are_you": (
            r"(?:who|what) are you|what(?:s| is) your name"
            rf"|{_YOU_CAN}(?:introduce yourself|tell me about yourself)"
            r"|are you (?:an? )?(?:ai|bot|chatbot|robot|human|person|real person|real)"
        ),
        "reply.help": (
            r"help(?: me)?|can you help(?: me)?|how can you help(?: me)?"
            r"|what (?:can|do) you do(?: for me)?|how (?:do|can) i use (?:you|this app)"
        ),
        "reply.questions": (
            # "sugest" and "suggeset" are common slips of the hand.
            rf"{_YOU_CAN}(?:sug\w+|give|show|recommend|propose)(?: me)?(?: {_SOME})?"
            r"(?: more)?(?: (?:good|sample|example|basic|starter))? questions?"
            r"(?: (?:to ask|to start|to start with|i can ask|for me))?"
            r"|(?:what|which)(?: questions)? (?:can|could|should) i ask(?: you)?"
        ),
        "reply.thanks": (
            r"(?:(?:ok|okay|great|perfect) )?(?:many thanks|thanks|thank you|thx)"
            r"(?: a lot| so much| very much)?"
        ),
        "reply.goodbye": (
            r"(?:good ?)?bye(?: bye)?(?: for now)?|good night|see you(?: later| tomorrow| soon)?"
            r"|have a (?:good|nice|great) (?:day|evening|night|weekend)"
        ),
    }.items()
}


def reply(question: str, name: str) -> str | None:
    """The fixed reply to a greeting or a basic question. None: the question asks for more.

    A greeting is returned with `name`, the display name of the user."""
    plain = re.sub(r"['\u2019]", "", question.casefold())
    rest = " ".join(re.findall(r"\w+", plain)).removesuffix(" please")
    said = []
    if greeting := _GREETING.match(rest):
        words = (greeting["day"] or "hello").capitalize()
        said.append(texts.text("reply.greeting", greeting=words, name=name))
        rest = rest[greeting.end() :].strip()
        if not rest:
            return f"{said[0]} {texts.text('reply.small_talk')}"
    for key, pattern in _REPLIES.items():
        if pattern.fullmatch(rest):
            return " ".join([*said, texts.text(key)])
    return None
