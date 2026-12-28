"""WhatsApp consent is tied to the number it was given for, under concurrent writers.

A tiny in-memory ``profiles`` table with the one property that matters here: an UPDATE applies
all of its ``eq`` filters atomically (PostgREST turns them into one ``UPDATE ... WHERE``) and
every write rotates ``updated_at``. A hook runs between a writer's read and its write, which is
where a concurrent phone change, STOP or preference save would land.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from copy import deepcopy
from typing import Any

import pytest
from app.errors import AppError
from app.routers.webhooks_whatsapp import _write_start_prefs, _write_stop
from app.services.notifications.dispatcher import marketing_consent_ok
from app.services.profile_consent import (
    update_profile_if_unchanged,
    whatsapp_consent_reset,
)

USER = "11111111-1111-1111-1111-111111111111"
OLD = "+260971000001"
NEW = "+260971000002"


class _Result:
    def __init__(self, data: Any) -> None:
        self.data = data


class _Table:
    def __init__(self, store: _Store) -> None:
        self.store = store
        self.mode = "select"
        self.payload: dict[str, Any] = {}
        self.filters: list[tuple[str, Any]] = []

    def select(self, _columns: str) -> _Table:
        self.mode = "select"
        return self

    def update(self, payload: dict[str, Any]) -> _Table:
        self.mode = "update"
        self.payload = payload
        return self

    def eq(self, column: str, value: Any) -> _Table:
        if column == "notif_prefs":
            value = json.loads(value)  # PostgREST compares jsonb with a JSON literal
        self.filters.append((column, value))
        return self

    def or_(self, _expression: str) -> _Table:
        return self  # no STOP time is stored in these tests

    def is_(self, column: str, value: Any) -> _Table:
        self.filters.append((column, None if value == "null" else value))
        return self

    def maybe_single(self) -> _Table:
        return self

    def execute(self) -> _Result:
        row = self.store.row
        if self.mode == "select":
            if not all(row.get(column) == value for column, value in self.filters):
                return _Result(None)
            result = _Result(deepcopy(row))
            self.store.after_read()
            return result
        if all(row.get(column) == value for column, value in self.filters):
            self.store.apply(self.payload)
            return _Result([deepcopy(row)])
        return _Result([])


class _Store:
    """One profile row; ``on_read`` fires once, right after the next read (a racing writer)."""

    def __init__(self, *, phone: str | None, notif_prefs: dict[str, Any], opted_in: bool) -> None:
        self.version = 0
        self.consent_phone: str | None = phone if opted_in else None
        self.row: dict[str, Any] = {
            "id": USER,
            "phone": phone,
            "notif_prefs": notif_prefs,
            "whatsapp_opt_in_at": "2026-12-01T08:00:00+00:00" if opted_in else None,
            "updated_at": "v0",
            "deleted_at": None,
        }
        self.on_read: Callable[[], None] | None = None

    def table(self, _name: str) -> _Table:
        return _Table(self)

    def after_read(self) -> None:
        hook, self.on_read = self.on_read, None
        if hook:
            hook()

    def apply(self, payload: dict[str, Any]) -> None:
        self.row.update(deepcopy(payload))
        if payload.get("whatsapp_opt_in_at"):
            self.consent_phone = self.row["phone"]  # consent evidence is for THIS number
        if "whatsapp_opt_in_at" in payload and payload["whatsapp_opt_in_at"] is None:
            self.consent_phone = None
        self.version += 1
        self.row["updated_at"] = f"v{self.version}"

    # Writers -------------------------------------------------------------------------------
    def change_phone(self, new_phone: str) -> None:
        def bind(row: dict[str, Any]) -> dict[str, Any] | None:
            if row.get("phone") == new_phone:
                return None
            return {"phone": new_phone, **whatsapp_consent_reset(row.get("notif_prefs"))}

        update_profile_if_unchanged(self, USER, bind)

    def save_whatsapp_yes(self) -> None:
        def build(row: dict[str, Any]) -> dict[str, Any]:
            prefs = {**(row.get("notif_prefs") or {}), "whatsapp": True}
            updates: dict[str, Any] = {"notif_prefs": prefs}
            if not row.get("whatsapp_opt_in_at"):
                updates["whatsapp_opt_in_at"] = "2026-12-21T09:00:00+00:00"
            return updates

        update_profile_if_unchanged(self, USER, build)

    def stop(self, from_phone: str) -> None:
        profile = {"id": USER, "phone": from_phone, "notif_prefs": self.row["notif_prefs"]}
        _write_stop(self, profile, stop_at_iso="2026-12-21T10:00:00+00:00")

    def start(self, from_phone: str) -> None:
        _write_start_prefs(self, USER, start_at_iso="2026-12-21T10:00:00+00:00", phone=from_phone)

    # Invariant -------------------------------------------------------------------------------
    def assert_consent_belongs_to_current_phone(self) -> None:
        if self.row["whatsapp_opt_in_at"]:
            assert self.consent_phone == self.row["phone"]

    def queued_marketing_whatsapp_allowed(self) -> bool:
        return marketing_consent_ok("whatsapp", self.row, self.row["notif_prefs"])


def _opted_in_on_old_phone() -> _Store:
    return _Store(phone=OLD, notif_prefs={"whatsapp": True, "email": True}, opted_in=True)


def test_phone_change_withdraws_consent_before_any_queued_marketing_send() -> None:
    store = _opted_in_on_old_phone()
    assert store.queued_marketing_whatsapp_allowed() is True
    store.change_phone(NEW)
    assert store.queued_marketing_whatsapp_allowed() is False
    store.assert_consent_belongs_to_current_phone()


def test_preference_save_racing_a_phone_change_cannot_consent_the_new_number() -> None:
    # The save reads the row (opted out, old number); the phone changes; the save then writes.
    store = _Store(phone=OLD, notif_prefs={"whatsapp": False}, opted_in=False)
    store.on_read = lambda: store.change_phone(NEW)
    store.save_whatsapp_yes()
    # The stale write matched nothing and was rebuilt from the new state: the user's explicit
    # "yes" is recorded against the number that is on the profile now, never a leftover.
    store.assert_consent_belongs_to_current_phone()
    assert store.row["phone"] == NEW


def test_phone_change_racing_a_preference_save_keeps_only_the_reset() -> None:
    store = _opted_in_on_old_phone()
    saved: list[bool] = []

    def racing_save() -> None:
        store.save_whatsapp_yes()
        saved.append(True)

    store.on_read = racing_save  # lands between the phone change's read and its write
    store.change_phone(NEW)
    assert saved == [True]
    assert store.row["phone"] == NEW
    assert store.row["whatsapp_opt_in_at"] is None
    assert store.row["notif_prefs"]["whatsapp"] is False
    assert store.queued_marketing_whatsapp_allowed() is False
    store.assert_consent_belongs_to_current_phone()


def test_phone_change_racing_stop_leaves_no_consent() -> None:
    store = _opted_in_on_old_phone()
    store.on_read = lambda: store.stop(OLD)
    store.change_phone(NEW)
    assert store.row["whatsapp_opt_in_at"] is None
    assert store.queued_marketing_whatsapp_allowed() is False


def test_stop_after_phone_change_from_the_old_number_does_not_touch_the_new_profile() -> None:
    store = _opted_in_on_old_phone()
    store.change_phone(NEW)
    before = deepcopy(store.row)
    store.stop(OLD)
    assert store.row == before


def test_start_from_a_replaced_number_cannot_consent_the_new_number() -> None:
    store = _Store(phone=OLD, notif_prefs={"whatsapp": False}, opted_in=False)
    store.change_phone(NEW)
    store.start(OLD)  # a late START typed on the old SIM
    assert store.row["whatsapp_opt_in_at"] is None
    assert store.queued_marketing_whatsapp_allowed() is False


def test_start_from_the_current_number_records_consent_for_it() -> None:
    store = _Store(phone=NEW, notif_prefs={"whatsapp": False}, opted_in=False)
    store.start(NEW)
    assert store.queued_marketing_whatsapp_allowed() is True
    store.assert_consent_belongs_to_current_phone()


def test_stop_racing_a_preference_save_never_leaves_stale_consent() -> None:
    store = _opted_in_on_old_phone()
    store.on_read = lambda: store.stop(OLD)  # STOP lands after the save's read
    store.save_whatsapp_yes()
    # The save is rebuilt on top of STOP and is the later explicit act; either way the stored
    # consent evidence matches the prefs that were written with it, in one statement.
    assert bool(store.row["whatsapp_opt_in_at"]) == store.row["notif_prefs"]["whatsapp"]
    store.assert_consent_belongs_to_current_phone()


def test_a_writer_that_keeps_losing_the_race_fails_cleanly() -> None:
    store = _opted_in_on_old_phone()

    def always_conflicting(row: dict[str, Any]) -> dict[str, Any]:
        store.apply({"display_name": "x"})  # someone else writes before every attempt
        return {"notif_prefs": {"whatsapp": True}}

    with pytest.raises(AppError) as excinfo:
        update_profile_if_unchanged(store, USER, always_conflicting)
    assert excinfo.value.code == "account.profile_busy"
    assert excinfo.value.http_status == 409


def test_soft_deleted_profile_is_never_read_or_written() -> None:
    store = _opted_in_on_old_phone()
    store.row["deleted_at"] = "2026-12-20T10:00:00+00:00"
    built: list[bool] = []

    def build(row: dict[str, Any]) -> dict[str, Any]:
        built.append(True)
        return {"notif_prefs": {"whatsapp": True}}

    assert update_profile_if_unchanged(store, USER, build) is None
    assert built == []
    assert store.version == 0
