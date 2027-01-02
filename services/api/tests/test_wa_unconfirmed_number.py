"""A shop number that is no longer confirmed by SMS code gets no WhatsApp help.

The profile can hold a typed number; only the number confirmed by SMS code counts. It is
checked on receipt and again before a queued reply is sent.
"""

from __future__ import annotations

from typing import Any

import app.routers.webhooks_whatsapp  # noqa: F401  (loads the WhatsApp modules in order)
import pytest
from app.services.whatsapp.reply import session_allowed
from app.services.whatsapp.vendor_menu import handle_vendor_menu
from tests.test_wa_vendor_menu import OWNER_ID, PHONE, _allow, _Client, _world

_UNCONFIRMED: dict[str, dict[str, Any]] = {
    "not confirmed": {"phone": PHONE.lstrip("+"), "phone_confirmed_at": None},
    "another confirmed number": {
        "phone": "260971000077",
        "phone_confirmed_at": "2026-12-01T00:00:00Z",
    },
}


def _with_auth(world: dict[str, list[dict[str, Any]]], **auth: Any) -> _Client:
    world["auth_users"] = [{"id": OWNER_ID, **auth}]
    return _Client(world)


def test_confirmed_number_still_works(monkeypatch: pytest.MonkeyPatch) -> None:
    _allow(monkeypatch)
    client = _with_auth(
        _world(menu=True), phone=PHONE.lstrip("+"), phone_confirmed_at="2026-12-01T00:00:00Z"
    )
    assert handle_vendor_menu(client, phone=PHONE, text="hi", inbound_message_id="m1") is True


@pytest.mark.parametrize("case", list(_UNCONFIRMED))
def test_unconfirmed_number_is_refused_on_receipt(
    monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    _allow(monkeypatch)
    client = _with_auth(_world(menu=True), **_UNCONFIRMED[case])
    assert client.world["profiles"][0]["phone"] == PHONE  # the typed profile number matches
    assert handle_vendor_menu(client, phone=PHONE, text="hi", inbound_message_id="m2") is False
    assert client.inserts == []


@pytest.mark.parametrize("case", list(_UNCONFIRMED))
def test_number_unconfirmed_after_queueing_is_refused_before_sending(
    monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    _allow(monkeypatch)
    client = _with_auth(
        _world(menu=True), phone=PHONE.lstrip("+"), phone_confirmed_at="2026-12-01T00:00:00Z"
    )
    assert handle_vendor_menu(client, phone=PHONE, text="hi", inbound_message_id="m3") is True
    payload = client.inserts[0]["payload"]
    assert session_allowed(client, payload)
    client.world["auth_users"] = [{"id": OWNER_ID, **_UNCONFIRMED[case]}]
    assert not session_allowed(client, payload)
