"""STOP is read generously, but a message about an order never opts anyone out."""

from __future__ import annotations

import pytest
from app.services.whatsapp.keywords import read_opt_keyword


@pytest.mark.parametrize(
    "text",
    [
        "STOP",
        " stop ",
        "Stop.",
        "STOP!!!",
        "stop 🙏",
        "*STOP*",
        "“Stop”",
        "stop stop",
        "please stop",
        "Stop please",
        "stop it",
        "stop now, thanks",
        "STOP ALL",
        "stopall",
        "stop messages",
        "Stop all these messages",
        "stop your marketing messages please",
        "stop promotions",
        "Stop sending me messages",
        "stop sending me any more messages",
        "pls stop texting me",
        "stop messaging me",
        "no more messages",
        "Don't send me messages",
        "don’t message me again",
        "do not contact me",
        "unsubscribe",
        "Unsubscribe me from your messages",
        "I want to unsubscribe",
        "opt out",
        "opt-out",
        "OPTOUT",
        "remove me from this list",
        "quit",
        "end",
        "Arrêter",
        "me désabonner",
        "退订",
        "stop messages on whatsapp",
        "Stop sending me messages from Convergeo",
        "unsubscribe from vergeo5",
        "I want to stop receiving messages",
        "stop receiving messages",
        "I don't want to receive messages anymore",
        "I don’t want your messages",
        "Can you please stop messaging me?",
        "could you stop sending me messages",
        "stop sending me messages?",
        "opt me out",
        "Unsubscribe me from this list",
        "remove my number",
        "ok stop",
        "Stop boss",
        "don't send me anything",
        "stop calling me",
        "leave me alone",
        "cancel my subscription",
        "cancel messages",
        "STOP. Do not message me again",
        "Stop, I don't want messages",
        "just stop",
        "I said stop",
        "stop please stop",
        "stop that",
        "no messages",
        "cancel all marketing messages",
        "STOP - no more messages",
        "Stop: do not message me",
        "take me off your list",
        "unsub",
    ],
)
def test_the_usual_ways_to_write_stop(text: str) -> None:
    assert read_opt_keyword(text) == "stop"


@pytest.mark.parametrize(
    "text",
    [
        "cancel",
        "Cancel please",
        "cancel my order",
        "stop my order",
        "please stop the delivery",
        "Stop order 12AB34CD",
        "stop sending the fridge",
        "stop the payment",
        "don't send it yet",
        "do not send my order",
        "don't contact the shop",
        "I want to stop",
        "how do I stop messages?",
        "stop?",
        "unsubscribe?",
        "can you stop my order?",
        "I don't want to receive the fridge",
        "I don't want it",
        "please don't call the rider",
        "stop getting the order ready",
        "cancel all",
        "cancel the offer",
        "cancel promotion",
        "cancel anything",
        "I don't want anything",
        "don't send anything",
        "don't call the rider",
        "Stop. Where is my order",
        "no, send the updates",
        "No update",
        "no updates",
        "No. Updates please",
        "No, offer",
        "no message",
        "no",
        "cancel the updates to my address",
        "end of month",
        "is this the last stop",
        "non-stop",
        "remove this item",
        "",
        "🙏",
        "stop " * 30,
    ],
)
def test_anything_else_is_an_ordinary_message(text: str) -> None:
    assert read_opt_keyword(text) is None


@pytest.mark.parametrize("text", ["START", "start.", " Subscribe ", "unstop"])
def test_start_is_one_word(text: str) -> None:
    assert read_opt_keyword(text) == "start"


@pytest.mark.parametrize("text", ["start my order", "please start", "when do you start"])
def test_start_is_never_guessed(text: str) -> None:
    assert read_opt_keyword(text) is None
