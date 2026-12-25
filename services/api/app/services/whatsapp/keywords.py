"""Ways people write STOP and START.

Meta: "You must respect all requests (either on or off WhatsApp) by a person to block,
discontinue, or otherwise opt out of communications". So STOP is read generously, but only
when the whole message is about our messages: "cancel", "stop my order" and "don't send it
yet" are about an order and never opt anyone out.

Bemba and Nyanja words wait for a fluent speaker.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Literal

_ABOUT = r"(?: (?:any|all|these|those|this|the|your|more|marketing|whatsapp|convergeo))*"
_MESSAGES = (
    r"(?: (?:messages?|msgs?|texts?|sms|whatsapps?|ads?|adverts?|offers?|promos?|promotions?"
    r"|marketing|updates?|notifications?|spam))"
)
_SENDING = r"(?:sending|messaging|texting|contacting|spamming|bothering|disturbing)"
_STOP = re.compile(
    r"(?:(?:please|pls|plz|kindly|hi|hello) )*"
    r"(?:"
    r"stop(?: stop)*|stop ?all|stop (?:it|this)"
    rf"|stop{_ABOUT}{_MESSAGES}"
    rf"|stop {_SENDING}(?: me)?(?:{_ABOUT}{_MESSAGES})?"
    rf"|(?:no more|(?:do not|dont) send(?: me)?){_ABOUT}{_MESSAGES}"
    r"|(?:do not|dont) (?:message|msg|text|contact|whatsapp) me"
    r"|(?:i want to |i would like to )?(?:unsubscribe|opt ?out)(?: me)?"
    rf"(?: (?:from|of){_ABOUT}{_MESSAGES}?)?"
    r"|remove me(?: from (?:the|your|this) list)?"
    r"|quit|end"
    r"|arret(?:er|ez)?|(?:me )?desabonner|desabonnez moi"
    r"|退订|停止"
    r")"
    r"(?: (?:please|pls|plz|now|anymore|any more|again|thanks|thank you))*"
)
_START = frozenset({"start", "subscribe", "unstop"})


def _plain(text: str) -> str:
    """Lower case, no accents, apostrophes, punctuation or emoji, single spaces."""
    lowered = unicodedata.normalize("NFKD", text.casefold())
    letters = "".join(c for c in lowered if not unicodedata.combining(c) and c not in "'’‘`")
    return " ".join(re.sub(r"[\W_]+", " ", letters).split())


def read_opt_keyword(text: str) -> Literal["stop", "start"] | None:
    """What the whole message asks for, or None when it is about anything else."""
    # A long text is a real message for a person, whatever word it starts with.
    if len(text) > 100:
        return None
    # A question is not a request to opt out.
    if "?" in text:
        return None
    plain = _plain(text)
    if _STOP.fullmatch(plain):
        return "stop"
    return "start" if plain in _START else None
