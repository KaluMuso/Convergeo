"""Admin records say that a contact changed without repeating the whole contact."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from app.core.auth import CurrentUser
from app.routers import admin_dispatch
from app.routers.admin_branches import _flag_out
from app.routers.admin_dispatch import _contact_changed, _courier_audit

COURIER: dict[str, Any] = {
    "id": "c1",
    "name": "Courier",
    "active": True,
    "zones": [],
    "contact_whatsapp_e164": "+260970000123",
    "contact_email": "dispatch@courier.test",
}


def test_courier_record_masks_the_contacts() -> None:
    record = _courier_audit(COURIER)
    assert record["contact_phone"] == "***123"
    assert record["contact_email"] == "d***@courier.test"
    text = json.dumps(record)
    assert "260970000" not in text
    assert "dispatch@" not in text


def test_courier_without_contacts_records_none() -> None:
    record = _courier_audit({**COURIER, "contact_whatsapp_e164": None, "contact_email": None})
    assert record["contact_phone"] is None
    assert record["contact_email"] is None


def test_a_change_that_masks_the_same_is_still_recorded_as_a_change() -> None:
    other = {**COURIER, "contact_whatsapp_e164": "+260960000123"}
    assert _courier_audit(other)["contact_phone"] == _courier_audit(COURIER)["contact_phone"]
    assert _contact_changed(COURIER, other) is True
    assert _contact_changed(COURIER, {**COURIER, "name": "New name"}) is False
    assert _contact_changed({"contact_email": None}, {"contact_email": ""}) is False


def test_courier_routes_write_the_masked_record(monkeypatch: pytest.MonkeyPatch) -> None:
    before = {**COURIER, "integration_kind": "manual", "notes": None}
    after = {**before, "contact_email": "other@courier.test"}
    service = "app.routers.admin_dispatch.courier_service"
    monkeypatch.setattr(f"{service}.create_courier", lambda _data: before)
    monkeypatch.setattr(f"{service}.get_courier", lambda _id: before)
    monkeypatch.setattr(f"{service}.update_courier", lambda _id, _data: after)
    admin = CurrentUser(id=str(uuid4()), roles=frozenset({"admin"}), token="t")
    body = admin_dispatch.CourierIn(name="Courier", contact_email="other@courier.test")
    recorder = MagicMock()

    admin_dispatch.create_courier(body, admin, recorder)
    assert recorder.record.call_args.kwargs["after"] == _courier_audit(before)

    admin_dispatch.update_courier(uuid4(), body, admin, recorder)
    change = recorder.record.call_args.kwargs
    assert change["before"]["contact_email"] == "d***@courier.test"
    assert change["after"]["contact_email"] == "o***@courier.test"
    assert change["after"]["contact_changed"] is True


def test_branch_flag_shows_only_the_end_of_another_owners_numbers() -> None:
    flag = _flag_out(
        {
            "id": "f1",
            "vendor_id": "v1",
            "kind": "payout_match",
            "details": {
                "payout_msisdn": "+260970000123",
                "phone": "+260960000456",
                "field": "payout",
            },
        },
        {},
    )
    assert flag.details == {"payout_msisdn": "***123", "phone": "***456", "field": "payout"}
