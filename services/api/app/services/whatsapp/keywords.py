"""Ways people write STOP and START.

Meta: "You must respect all requests (either on or off WhatsApp) by a person to block,
discontinue, or otherwise opt out of communications". So STOP is read generously, but only
when the whole message is about our messages: "cancel", "stop my order" and "don't send it
yet" are about an order and never opt anyone out.

A lone "cancel" may mean either; the message menus ask which (#1840). Bemba and Nyanja words
wait for a fluent speaker.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Literal

_ABOUT = r"(?: (?:any|all|more|these|those|this|the|your|marketing|whatsapp|convergeo|vergeo5))*"
_MESSAGES = (
    r"(?: (?:messages?|msgs?|texts?|sms|whatsapps?|ads?|adverts?|offers?|promos?|promotions?"
    r"|marketing|updates?|notifications?|spam))"
)
_SENDING = (
    r"(?:sending|messaging|texting|contacting|calling|spamming|bothering|disturbing"
    r"|receiving|getting)"
)
_NOT = r"(?:do not|dont)"
_BEFORE = (
    r"(?:(?:please|pls|plz|kindly|just|i said|hi|hello|hey|ok|okay|(?:can|could|will|would) you"
    r"|i want you to) )*"
)
_WISH = r"(?:i want to |i would like to |id like to )?"
_LIST = r"(?: from (?:the|your|this) list)?"
_AFTER = (
    r"(?: (?:please|pls|plz|now|anymore|any more|again|thanks|thank you|boss|sir|madam|guys"
    r"|on whatsapp|from (?:you|convergeo|vergeo5)|convergeo|vergeo5))*"
)
_STOP = re.compile(
    rf"{_BEFORE}"
    r"(?:"
    r"stop(?: (?:please )?stop)*|stop ?all|stop (?:it|this|that)"
    rf"|stop{_ABOUT}{_MESSAGES}"
    r"|cancel(?: (?:all|any|the|these|your|my|whatsapp|marketing))*"
    r" (?:messages|texts|notifications|subscription)"
    rf"|{_WISH}stop {_SENDING}(?: me)?(?:{_ABOUT}{_MESSAGES})?"
    r"|no (?:messages|msgs|texts|spam)"
    rf"|(?:no more|{_NOT} send(?: me)?){_ABOUT}{_MESSAGES}|{_NOT} send me anything"
    rf"|i {_NOT} want(?: to (?:receive|get))?{_ABOUT}{_MESSAGES}"
    rf"|{_NOT} (?:message|msg|text|contact|call|whatsapp) me"
    rf"|{_WISH}(?:unsubscribe|opt ?out)(?: me)?(?:{_LIST}|(?: (?:from|of){_ABOUT}{_MESSAGES}?)?)"
    rf"|opt me out|unsub|remove (?:me|my number){_LIST}|take me off(?: (?:the|your|this) list)?"
    r"|leave me alone|quit|end"
    r"|arret(?:er|ez)?|(?:me )?desabonner|desabonnez moi"
    r"|退订|停止"
    r")"
    rf"{_AFTER}"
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
    plain = _plain(text)
    # "STOP. Do not message me again": every part has to say it.
    parts = [part for part in map(_plain, re.split(r"[.,;:!\n]+| [-\u2013\u2014]+ ", text)) if part]
    # "Stop?" asks something. "Can you stop messaging me?" is a request, however it ends.
    if "?" in text and len(plain.split()) < 3:
        return None
    if _STOP.fullmatch(plain) or (parts and all(map(_STOP.fullmatch, parts))):
        return "stop"
    return "start" if plain in _START else None
