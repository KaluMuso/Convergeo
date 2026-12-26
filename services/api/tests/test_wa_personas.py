"""Who is writing on WhatsApp: every rule must hold, and a failed check never guesses."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from app.services.identity import AuthLookupError
from app.services.whatsapp.flags import PERSONA_FLAGS
from app.services.whatsapp.personas import UNKNOWN, Role, Sender, enter, identify

PHONE = "+260970000001"
ALL = tuple(PERSONA_FLAGS)
CUSTOMER = Role("customer", profile_id="person")
VENDOR = Role("vendor", profile_id="person", vendor_id="shop")
ADMIN = Role("admin", profile_id="boss")
Row = dict[str, Any]


class _Query:
    def __init__(self, db: FakeDb, table: str) -> None:
        self.db, self.table = db, table
        self.tests: list[Any] = []
        self.changes: Row | None = None
        self.most: int | None = None

    def select(self, *_: Any) -> _Query:
        return self

    def limit(self, most: int) -> _Query:
        self.most = most
        return self

    def update(self, changes: Row) -> _Query:
        self.changes = changes
        return self

    def eq(self, column: str, value: Any) -> _Query:
        self.tests.append(lambda row: row.get(column) == value)
        return self

    def in_(self, column: str, values: list[Any]) -> _Query:
        self.tests.append(lambda row: row.get(column) in values)
        return self

    def is_(self, column: str, _null: str) -> _Query:
        self.tests.append(lambda row: row.get(column) is None)
        return self

    def execute(self) -> SimpleNamespace:
        self.db.reads.append(self.table)
        if self.table in self.db.broken:
            raise RuntimeError("database is down")
        found = [r for r in self.db.tables.get(self.table, []) if all(t(r) for t in self.tests)]
        for row in found:
            row.update(self.changes or {})
        return SimpleNamespace(data=[dict(row) for row in found[: self.most]])


class FakeDb:
    """One person who is a confirmed customer. Tests add the other roles."""

    def __init__(self, *personas: str) -> None:
        self.reads: list[str] = []
        self.broken: set[str] = set()
        self.auth_phones: dict[str, str | None] = {"person": PHONE[1:]}
        self.auth_down = False
        self.auth = SimpleNamespace(admin=SimpleNamespace(get_user_by_id=self._user))
        self.session: Row = {
            "id": "s1",
            "persona": None,
            "profile_id": None,
            "vendor_id": None,
            "node": "root",
            "state": {},
        }
        self.tables: dict[str, list[Row]] = {
            "feature_flags": [{"flag": PERSONA_FLAGS[p], "enabled": True} for p in personas],
            "profiles": [{"id": "person", "phone": PHONE, "deleted_at": None}],
            "wa_sessions": [self.session],
        }

    def _user(self, user_id: str) -> SimpleNamespace:
        if self.auth_down:
            raise RuntimeError("sign-in service is down")
        phone = self.auth_phones.get(user_id)
        return SimpleNamespace(
            user=SimpleNamespace(phone=phone, phone_confirmed_at="2026-12-01" if phone else None)
        )

    def table(self, name: str) -> _Query:
        return _Query(self, name)

    def with_vendor(self, **changes: Any) -> FakeDb:
        shop = {"id": "shop", "owner_user_id": "person", "status": "active", "kyc_tier": 1}
        self.tables["vendors"] = [{**shop, **changes}]
        self.tables["whatsapp_vendor_numbers"] = [
            {"vendor_id": "shop", "phone": PHONE, "revoked_at": None}
        ]
        return self

    def with_admin(self, *roles: str, revoked_at: str | None = None) -> FakeDb:
        self.tables["admin_whatsapp_allowlist"] = [
            {"profile_id": "boss", "phone": PHONE, "revoked_at": revoked_at}
        ]
        self.tables["user_roles"] = [{"user_id": "boss", "role": role} for role in roles]
        return self


def _who(db: FakeDb) -> Sender | None:
    return identify(db, phone=PHONE, session_id="s1")


def _role(db: FakeDb) -> Role | None:
    sender = _who(db)
    assert sender is not None
    return sender.role


def test_with_every_menu_off_nobody_is_looked_up() -> None:
    db = FakeDb().with_vendor()
    assert _who(db) is None
    assert db.reads == ["feature_flags"]


def test_a_flag_that_is_off_does_not_count_as_on() -> None:
    db = FakeDb("customer")
    db.tables["feature_flags"][0]["enabled"] = False
    assert _who(db) is None


def test_a_confirmed_customer_gets_the_customer_menu_and_a_session() -> None:
    db = FakeDb(*ALL)
    assert _who(db) == Sender(role=CUSTOMER, recognised=True)
    assert (db.session["persona"], db.session["profile_id"]) == ("customer", "person")


@pytest.mark.parametrize("saved", [PHONE, PHONE[1:], "0970000001"])
def test_a_customer_is_found_however_the_number_was_saved(saved: str) -> None:
    db = FakeDb(*ALL)
    db.tables["profiles"][0]["phone"] = saved
    assert _role(db) == CUSTOMER


def _unconfirmed(db: FakeDb) -> None:
    db.auth_phones["person"] = None


def _confirmed_another_number(db: FakeDb) -> None:
    db.auth_phones["person"] = "260970000002"


def _another_profile(db: FakeDb) -> None:
    db.tables["profiles"][0].update(id="someone else")


def _deleted(db: FakeDb) -> None:
    db.tables["profiles"][0]["deleted_at"] = "2026-12-01"


@pytest.mark.parametrize(
    "change", [_unconfirmed, _confirmed_another_number, _another_profile, _deleted]
)
def test_an_unproven_number_is_unknown(change: Any) -> None:
    db = FakeDb(*ALL)
    change(db)
    assert _who(db) == Sender(role=UNKNOWN, recognised=False)


def test_a_copy_of_the_number_on_another_profile_does_not_hide_the_owner() -> None:
    db = FakeDb(*ALL)
    db.tables["profiles"].insert(0, {"id": "old owner", "phone": PHONE[1:], "deleted_at": None})
    assert _role(db) == CUSTOMER


def test_two_confirmed_accounts_match_nobody() -> None:
    db = FakeDb(*ALL)
    db.tables["profiles"].append({"id": "other", "phone": PHONE[1:], "deleted_at": None})
    db.auth_phones["other"] = PHONE[1:]
    assert _role(db) == UNKNOWN


def test_a_shop_owner_who_confirmed_a_new_number_is_not_a_vendor_on_the_old_one() -> None:
    db = FakeDb(*ALL).with_vendor()
    db.auth_phones["person"] = "260970000002"
    assert _role(db) == UNKNOWN


@pytest.mark.parametrize("changes", [{"status": "suspended"}, {"kyc_tier": 0}, {"kyc_tier": None}])
def test_a_suspended_or_unchecked_shop_is_not_a_vendor(changes: Row) -> None:
    assert _role(FakeDb(*ALL).with_vendor(**changes)) == CUSTOMER


def test_a_revoked_shop_number_is_not_a_vendor() -> None:
    db = FakeDb(*ALL).with_vendor()
    db.tables["whatsapp_vendor_numbers"][0]["revoked_at"] = "2026-12-01"
    assert _role(db) == CUSTOMER


@pytest.mark.parametrize("role", ["admin", "superadmin"])
def test_an_admin_needs_the_allowlist_and_the_role(role: str) -> None:
    db = FakeDb("admin").with_admin(role)
    assert _role(db) == ADMIN


@pytest.mark.parametrize(
    "db",
    [
        FakeDb("admin", "unknown").with_admin(),
        FakeDb("admin", "unknown").with_admin("moderator"),
        FakeDb("admin", "unknown").with_admin("admin", revoked_at="2026-12-01"),
    ],
    ids=["no role", "smaller role", "revoked"],
)
def test_half_an_admin_is_no_admin(db: FakeDb) -> None:
    assert _role(db) == UNKNOWN


def test_the_admin_role_without_the_allowlist_is_not_enough() -> None:
    db = FakeDb("admin", "unknown").with_admin("admin")
    db.tables["admin_whatsapp_allowlist"] = []
    assert _role(db) == UNKNOWN


def test_the_allowlist_and_the_role_of_other_people_do_not_count() -> None:
    db = FakeDb("admin", "unknown").with_admin("admin")
    db.tables["admin_whatsapp_allowlist"][0]["phone"] = "+260970000002"
    assert _role(db) == UNKNOWN
    db = FakeDb("admin", "unknown").with_admin("admin")
    db.tables["user_roles"][0]["user_id"] = "another admin"
    assert _role(db) == UNKNOWN


def test_two_roles_ask_which_menu_and_change_nothing_yet() -> None:
    db = FakeDb(*ALL).with_vendor()
    assert _who(db) == Sender(role=None, choices=(VENDOR, CUSTOMER), recognised=True)
    assert db.session["persona"] is None


def test_the_choice_is_remembered_with_its_place_in_the_menu() -> None:
    db = FakeDb(*ALL).with_vendor()
    enter(db, "s1", VENDOR)
    db.session.update(node="orders", state={"page": 2})
    sender = _who(db)
    assert sender is not None
    assert (sender.role, sender.node, sender.state) == (VENDOR, "orders", {"page": 2})
    # Still there, so the menu can offer to switch.
    assert sender.choices == (VENDOR, CUSTOMER)


def test_a_remembered_role_that_was_lost_is_not_kept() -> None:
    db = FakeDb(*ALL).with_vendor()
    enter(db, "s1", VENDOR)
    db.session.update(node="orders", state={"page": 2})
    db.tables["vendors"][0]["status"] = "suspended"
    assert _who(db) == Sender(role=CUSTOMER, recognised=True)
    assert (db.session["persona"], db.session["vendor_id"]) == ("customer", None)
    assert (db.session["node"], db.session["state"]) == ("root", {})


def test_a_session_of_another_account_starts_again() -> None:
    db = FakeDb(*ALL)
    db.session.update(persona="customer", profile_id="previous owner", node="orders")
    assert _who(db) == Sender(role=CUSTOMER, recognised=True)
    assert (db.session["profile_id"], db.session["node"]) == ("person", "root")


def test_a_role_whose_menu_is_off_is_unknown_but_recognised() -> None:
    db = FakeDb("customer", "unknown").with_admin("admin")
    db.auth_phones["person"] = None
    for _ in range(2):
        assert _who(db) == Sender(role=UNKNOWN, recognised=True)


def test_nothing_happens_for_unknown_numbers_while_their_menu_is_off() -> None:
    db = FakeDb("customer").with_admin("admin")
    db.auth_phones["person"] = None
    assert _who(db) is None
    assert db.session["persona"] is None


def test_a_role_is_not_offered_while_its_menu_is_off() -> None:
    assert _who(FakeDb("customer").with_vendor()) == Sender(role=CUSTOMER, recognised=True)


@pytest.mark.parametrize(
    "table",
    [
        "feature_flags",
        "admin_whatsapp_allowlist",
        "whatsapp_vendor_numbers",
        "profiles",
        "wa_sessions",
    ],
)
def test_a_failed_check_is_an_error_and_not_an_unknown_number(table: str) -> None:
    db = FakeDb(*ALL)
    db.broken.add(table)
    with pytest.raises(RuntimeError):
        _who(db)


def test_a_sign_in_outage_is_an_error_and_not_an_unknown_number() -> None:
    db = FakeDb(*ALL)
    db.auth_down = True
    with pytest.raises(AuthLookupError):
        _who(db)


def test_a_session_that_just_ended_is_an_error() -> None:
    db = FakeDb(*ALL)
    db.tables["wa_sessions"] = []
    with pytest.raises(RuntimeError, match="session ended"):
        _who(db)
    with pytest.raises(RuntimeError, match="session ended"):
        enter(db, "s1", CUSTOMER)
