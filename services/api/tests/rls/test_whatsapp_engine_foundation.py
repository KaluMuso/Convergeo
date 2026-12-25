"""WhatsApp engine tables: replay, sessions, tickets, spending caps and who may read them.

Runs on the fully migrated database. Single-connection cases roll back; the race tests commit
rows in a month far in the past and remove them afterwards.
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from tests.rls.conftest import PERSONA_UIDS, Persona, PgConn

TABLES = (
    "wa_sessions",
    "wa_events",
    "admin_whatsapp_allowlist",
    "wa_confirmations",
    "wa_handoffs",
    "wa_handoff_replies",
    "wa_spend_ledger",
    "wa_spend_alerts",
    "wa_billing_imports",
)
FUNCTIONS = (
    "wa_open_event('x', '+260970000009', 'text', now())",
    "wa_open_handoff('+260970000009', null, 'unknown', now())",
    "wa_reserve_spend(gen_random_uuid(), 'utility', true)",
    "wa_settle_spend(gen_random_uuid(), true)",
    "wa_engine_purge()",
    "wa_config_bigint('wa_cap_total_usd_micro', 1)",
)
PHONE = "+260970000009"
RACE_NOW = "2020-02-10T10:00:00Z"
RACE_MONTH = "2020-02-01"


def _script(db: PgConn, body: str) -> list[Any]:
    """Run in one rolled-back transaction; return every JSON line that was selected."""
    result = db.run_script(f"BEGIN;\n{body}\nROLLBACK;")
    assert result.ok, result.error
    return [json.loads(row) for row in result.rows if row[:1] in "{["]


def _hash() -> str:
    return uuid.uuid4().hex * 2


def _event(message_hash: str, sent: str = "now()", phone: str = PHONE) -> str:
    return f"SELECT public.wa_open_event('{message_hash}', '{phone}', 'text', {sent})::text;"


def _spend(category: str, *, essential: bool = True, outbox: str | None = None) -> str:
    return (
        f"SELECT public.wa_reserve_spend('{outbox or uuid.uuid4()}', '{category}', "
        f"{str(essential).lower()}, '{RACE_NOW}')::text;"
    )


def _set(name: str, value: int) -> str:
    return f"UPDATE public.platform_config SET value = '{value}' WHERE key = '{name}';"


# --- access -----------------------------------------------------------------------------


@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize("persona", [Persona.CUSTOMER, Persona.VENDOR, Persona.ADMIN])
def test_no_signed_in_client_can_read_the_tables(db: PgConn, table: str, persona: Persona) -> None:
    result = db.run_as(
        "authenticated", f"SELECT count(*) FROM public.{table};", user_id=PERSONA_UIDS[persona]
    )
    assert not result.ok and result.sqlstate == "42501"


@pytest.mark.parametrize("call", FUNCTIONS)
def test_no_client_can_call_the_functions(db: PgConn, call: str) -> None:
    anon = db.run_as("anon", f"SELECT public.{call};")
    signed_in = db.run_as(
        "authenticated", f"SELECT public.{call};", user_id=PERSONA_UIDS[Persona.ADMIN]
    )
    assert anon.sqlstate == signed_in.sqlstate == "42501"


def test_every_new_flag_starts_off(db: PgConn) -> None:
    result = db.run(
        "SELECT count(*)::text || ':' || count(*) FILTER (WHERE enabled)::text "
        "FROM public.feature_flags WHERE flag LIKE 'wa\\_persona\\_%' "
        "OR flag IN ('whatsapp_engine', 'wa_spend_guard', 'wa_marketing')"
    )
    assert result.rows == ["8:0"]


def test_rates_and_caps_are_whole_numbers(db: PgConn) -> None:
    result = db.run(
        "SELECT key || '=' || (value #>> '{}') FROM public.platform_config "
        "WHERE key LIKE 'wa\\_%' ORDER BY key"
    )
    assert result.rows == [
        "wa_budget_alert_pct=80",
        "wa_cap_marketing_usd_micro=15000000",
        "wa_cap_total_usd_micro=60000000",
        "wa_emergency_cap_pct=125",
        "wa_rate_authentication_usd_micro=4000",
        "wa_rate_marketing_usd_micro=22500",
        "wa_rate_service_usd_micro=4000",
        "wa_rate_utility_usd_micro=4000",
        "wa_service_free_monthly=1000",
        "wa_unknown_daily_replies=10",
    ]


def test_a_changed_rate_is_audited(db: PgConn) -> None:
    rows = _script(
        db,
        _set("wa_rate_utility_usd_micro", 4100)
        + "SELECT json_build_object('n', count(*))::text FROM public.config_audit "
        "WHERE at = now() AND row_to_json(config_audit)::text "
        "LIKE '%wa_rate_utility_usd_micro%';",
    )
    assert rows == [{"n": 1}]


# --- replay and sessions ------------------------------------------------------------------


def test_a_redelivered_message_is_new_only_once(db: PgConn) -> None:
    message = _hash()
    first, second = _script(db, _event(message) + _event(message))
    assert first["new"] is True and first["node"] == "root"
    assert second == {"new": False}


def test_last_inbound_never_moves_back_and_never_into_the_future(db: PgConn) -> None:
    rows = _script(
        db,
        _event(_hash(), "now() - interval '5 minutes'")
        + _event(_hash(), "now() - interval '3 hours'")
        + "SELECT json_build_object('ok', last_inbound_at = now() - interval '5 minutes')::text "
        f"FROM public.wa_sessions WHERE phone = '{PHONE}';"
        + _event(_hash(), "now() + interval '2 days'")
        + "SELECT json_build_object('ok', last_inbound_at = now())::text "
        f"FROM public.wa_sessions WHERE phone = '{PHONE}';",
    )
    assert [row for row in rows if "ok" in row] == [{"ok": True}, {"ok": True}]


def test_a_session_restarts_after_a_day_of_silence(db: PgConn) -> None:
    rows = _script(
        db,
        _event(_hash(), "now() - interval '25 hours'")
        + "UPDATE public.wa_sessions SET persona = 'customer', node = 'orders', "
        f"profile_id = {_OWNER}, vendor_id = {_VENDOR} WHERE phone = '{PHONE}';"
        + _event(_hash(), "now() - interval '24 hours 30 minutes'")
        + _event(_hash())
        + "SELECT json_build_object('forgotten', profile_id IS NULL AND vendor_id IS NULL)::text "
        f"FROM public.wa_sessions WHERE phone = '{PHONE}';",
    )
    assert rows.pop() == {"forgotten": True}
    assert [(row["persona"], row["node"]) for row in rows] == [
        (None, "root"),
        ("customer", "orders"),
        (None, "root"),
    ]


_OWNER = "(SELECT owner_user_id FROM public.vendors ORDER BY id LIMIT 1)"
_VENDOR = "(SELECT id FROM public.vendors ORDER BY id LIMIT 1)"
_LIVE = f"""
UPDATE public.vendors SET status = 'active', kyc_tier = 1 WHERE id = {_VENDOR};
UPDATE public.profiles SET phone = '{PHONE}' WHERE id = {_OWNER};
INSERT INTO public.whatsapp_vendor_numbers (vendor_id, phone, bound_by)
  VALUES ({_VENDOR}, '{PHONE}', {_OWNER});
INSERT INTO public.wa_sessions (phone, persona, profile_id, vendor_id)
  VALUES ('{PHONE}', 'vendor', {_OWNER}, {_VENDOR});
INSERT INTO public.wa_confirmations (button_hash, phone, persona, action, action_hash, expires_at)
  VALUES (repeat('a', 64), '{PHONE}', 'vendor', 'x', repeat('b', 64), now() + interval '5 minutes');
INSERT INTO public.admin_whatsapp_allowlist (profile_id, phone, added_by)
  VALUES ({_OWNER}, '{PHONE}', {_OWNER});
INSERT INTO public.wa_handoffs (phone, profile_id, due_at) VALUES ('{PHONE}', {_OWNER}, now());
"""
_LEFT = f"""
SELECT json_build_object(
  'sessions', (SELECT count(*) FROM public.wa_sessions WHERE phone = '{PHONE}'),
  'confirmations', (SELECT count(*) FROM public.wa_confirmations WHERE phone = '{PHONE}'),
  'allowed', (SELECT count(*) FROM public.admin_whatsapp_allowlist
              WHERE phone = '{PHONE}' AND revoked_at IS NULL),
  'listed', (SELECT count(*) FROM public.admin_whatsapp_allowlist WHERE phone = '{PHONE}'),
  'handoffs', (SELECT count(*) FROM public.wa_handoffs WHERE phone = '{PHONE}'))::text;
"""


@pytest.mark.parametrize(
    ("change", "left"),
    [
        ("", (1, 1, 1, 1, 1)),
        (
            f"UPDATE public.profiles SET phone = '+260970000008' WHERE id = {_OWNER};",
            (0, 0, 0, 1, 1),
        ),
        (f"UPDATE public.profiles SET phone = NULL WHERE id = {_OWNER};", (0, 0, 0, 0, 0)),
        (f"UPDATE public.vendors SET status = 'suspended' WHERE id = {_VENDOR};", (0, 0, 1, 1, 1)),
        (f"UPDATE public.vendors SET kyc_tier = 2 WHERE id = {_VENDOR};", (0, 0, 1, 1, 1)),
        (
            "UPDATE public.whatsapp_vendor_numbers SET revoked_at = now(), "
            f"revoked_reason = 'admin_removed' WHERE phone = '{PHONE}';",
            (0, 0, 1, 1, 1),
        ),
    ],
    ids=["nothing", "new-number", "number-removed", "suspended", "kyc-changed", "unbound"],
)
def test_a_changed_account_ends_the_conversation(
    db: PgConn, change: str, left: tuple[int, ...]
) -> None:
    rows = _script(db, _LIVE + change + _LEFT)
    assert tuple(rows[-1].values()) == left


def test_suspending_a_shop_ends_a_session_that_does_not_name_it_yet(db: PgConn) -> None:
    rows = _script(
        db,
        _LIVE
        + f"UPDATE public.wa_sessions SET vendor_id = NULL WHERE phone = '{PHONE}';"
        + f"UPDATE public.vendors SET status = 'suspended' WHERE id = {_VENDOR};"
        + _LEFT,
    )
    assert (rows[-1]["sessions"], rows[-1]["confirmations"]) == (0, 0)


def test_deleting_an_account_without_a_phone_still_cleans_up(db: PgConn) -> None:
    rows = _script(
        db,
        f"UPDATE public.profiles SET phone = NULL WHERE id = {_OWNER};"
        + _LIVE[_LIVE.index("INSERT INTO public.wa_sessions") :]
        + f"UPDATE public.profiles SET deleted_at = now() WHERE id = {_OWNER};"
        + _LEFT,
    )
    assert set(rows[-1].values()) == {0}


def test_an_admin_number_other_than_the_profile_phone_is_cleared_too(db: PgConn) -> None:
    rows = _script(
        db,
        f"UPDATE public.profiles SET phone = '+260970000007' WHERE id = {_OWNER};"
        + _LIVE[_LIVE.index("INSERT INTO public.wa_sessions") :]
        + f"UPDATE public.profiles SET phone = '+260970000008' WHERE id = {_OWNER};"
        + _LEFT,
    )
    assert (rows[-1]["sessions"], rows[-1]["confirmations"], rows[-1]["allowed"]) == (0, 0, 0)


def test_the_number_is_always_locked_before_the_conversation(db: PgConn) -> None:
    """Same-table triggers run in name order. The other order can deadlock with an unbind."""
    result = db.run(
        "SELECT c.relname || ':' || t.tgname FROM pg_trigger t JOIN pg_class c ON c.oid = "
        "t.tgrelid WHERE c.relname IN ('profiles', 'vendors') AND (t.tgname LIKE "
        "'whatsapp\\_numbers%' OR t.tgname LIKE '%engine%') "
        "ORDER BY c.relname, t.tgname COLLATE \"C\""
    )
    assert result.rows == [
        "profiles:whatsapp_numbers_phone_change",
        "profiles:whatsapp_zz_engine_phone_change",
        "vendors:whatsapp_numbers_owner_change",
        "vendors:whatsapp_zz_engine_vendor_change",
    ]


def test_deleting_an_account_removes_tickets_from_an_earlier_number(db: PgConn) -> None:
    rows = _script(
        db,
        f"UPDATE public.profiles SET phone = '{PHONE}' WHERE id = {_OWNER};"
        + f"INSERT INTO public.wa_handoffs (phone, due_at) VALUES ('{PHONE}', now());"
        + f"UPDATE public.profiles SET phone = '+260970000008' WHERE id = {_OWNER};"
        + f"UPDATE public.profiles SET phone = NULL WHERE id = {_OWNER};"
        + _LEFT,
    )
    assert rows[-1]["handoffs"] == 0


# --- talk to a person ---------------------------------------------------------------------


def _handoff(phone: str = PHONE) -> str:
    return (
        f"SELECT public.wa_open_handoff('{phone}', null, 'unknown', "
        "now() + interval '4 hours')::text;"
    )


def test_one_ticket_a_day_and_a_closed_one_reopens(db: PgConn) -> None:
    rows = _script(
        db,
        _handoff()
        + _handoff()
        + f"UPDATE public.wa_handoffs SET status = 'closed' WHERE phone = '{PHONE}';"
        + _handoff()
        + "SELECT json_build_object('n', count(*), 'status', min(status))::text "
        f"FROM public.wa_handoffs WHERE phone = '{PHONE}';"
        + "UPDATE public.wa_handoffs SET opened_at = now() - interval '25 hours' "
        f"WHERE phone = '{PHONE}';" + _handoff(),
    )
    assert [row["new"] for row in rows if "new" in row] == [True, False, False, True]
    assert rows[3] == {"n": 1, "status": "open"}


def test_asking_again_after_an_answer_goes_back_in_the_queue(db: PgConn) -> None:
    rows = _script(
        db,
        _handoff()
        + "UPDATE public.wa_handoffs SET status = 'answered', due_at = now() - interval '1 hour' "
        + f"WHERE phone = '{PHONE}';"
        + _handoff()
        + "SELECT json_build_object('status', status, 'later', due_at > now())::text "
        + f"FROM public.wa_handoffs WHERE phone = '{PHONE}';",
    )
    assert rows[1]["new"] is False
    assert rows[2] == {"status": "open", "later": True}


def test_a_ticket_is_never_joined_by_another_account(db: PgConn) -> None:
    def ask(position: int) -> str:
        profile = f"(SELECT id FROM public.profiles ORDER BY id OFFSET {position} LIMIT 1)"
        return _handoff().replace("null, 'unknown'", f"{profile}, 'customer'")

    rows = _script(db, ask(0) + ask(1) + ask(0) + _handoff())
    assert [row["new"] for row in rows] == [True, True, False, True]
    assert rows[2]["id"] == rows[0]["id"]


def test_simultaneous_requests_open_one_ticket(db: PgConn) -> None:
    phone = "+260970000119"
    try:
        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(lambda _: db.run(_handoff(phone)), range(8)))
        assert all(result.ok for result in results)
        assert sum(json.loads(result.rows[0])["new"] for result in results) == 1
    finally:
        db.run(f"DELETE FROM public.wa_handoffs WHERE phone = '{phone}'")


# --- spending -----------------------------------------------------------------------------


def test_marketing_stops_at_its_cap_and_order_messages_continue(db: PgConn) -> None:
    rows = _script(
        db,
        _set("wa_cap_marketing_usd_micro", 45000)
        + _spend("marketing")
        + _spend("marketing")
        + _spend("marketing")
        + _spend("utility"),
    )
    assert [(row["allowed"], row["reason"]) for row in rows] == [
        (True, "reserved"),
        (True, "reserved"),
        (False, "marketing_cap"),
        (True, "reserved"),
    ]


def test_full_budget_stops_reminders_first_then_everything(db: PgConn) -> None:
    rows = _script(
        db,
        _set("wa_cap_total_usd_micro", 16000)
        + "".join(_spend("utility") for _ in range(4))
        + _spend("utility", essential=False)
        + _spend("utility")
        + _spend("utility"),
    )
    assert [row["reason"] for row in rows] == [
        *["reserved"] * 4,
        "budget_reached",
        "reserved",
        "emergency_cap",
    ]
    # 4 of 16 thousandths each: 80% is crossed by the fourth message, each alert comes once.
    assert [row["alerts"] for row in rows] == [
        [],
        [],
        [],
        ["budget_alert", "budget_reached"],
        [],
        [],
        ["emergency"],
    ]


def test_free_service_replies_cost_nothing_until_used_up(db: PgConn) -> None:
    rows = _script(
        db, _set("wa_service_free_monthly", 2) + "".join(_spend("service") for _ in range(3))
    )
    assert [row["total_usd_micro"] for row in rows] == [0, 0, 4000]


def test_a_retry_of_the_same_message_is_not_counted_twice(db: PgConn) -> None:
    outbox = str(uuid.uuid4())
    rows = _script(
        db,
        _spend("utility", outbox=outbox) + _spend("utility", outbox=outbox) + _spend("utility"),
    )
    assert rows[1]["reason"] == "already_reserved"
    assert rows[2]["total_usd_micro"] == 8000


def test_a_failed_message_gives_its_cost_back_and_late_failures_do_not(db: PgConn) -> None:
    failed, delivered, unknown = (str(uuid.uuid4()) for _ in range(3))
    settle = "SELECT public.wa_settle_spend('{}', {});"
    rows = _script(
        db,
        _spend("utility", outbox=failed)
        + _spend("utility", outbox=delivered)
        + settle.format(failed, "false")
        + settle.format(delivered, "true")
        + settle.format(delivered, "false")
        + _spend("utility", outbox=unknown)
        + settle.format(unknown, "null")
        + _spend("utility"),
    )
    assert rows[-1]["total_usd_micro"] == 12000


def test_a_new_month_starts_from_zero(db: PgConn) -> None:
    # 22:30 UTC on 29 February is already 1 March in Lusaka.
    later = _spend("utility").replace(RACE_NOW, "2020-02-29T22:30:00Z")
    rows = _script(db, _set("wa_cap_total_usd_micro", 4000) + _spend("utility") + later)
    assert [(row["month_start"], row["total_usd_micro"]) for row in rows] == [
        ("2020-02-01", 4000),
        ("2020-03-01", 4000),
    ]


@pytest.mark.parametrize("bad", ['"lots"', "-5", "1.5", "null"])
def test_a_broken_cap_setting_never_means_no_limit(db: PgConn, bad: str) -> None:
    rows = _script(
        db,
        f"UPDATE public.platform_config SET value = '{bad}' "
        "WHERE key = 'wa_cap_marketing_usd_micro';"
        "INSERT INTO public.wa_spend_ledger (outbox_id, month_start, category, "
        f"estimated_usd_micro) VALUES (gen_random_uuid(), '{RACE_MONTH}', 'marketing', 14990000);"
        + _spend("marketing"),
    )
    assert rows[0]["reason"] == "marketing_cap"


@pytest.fixture
def small_cap(db: PgConn) -> Generator[None, None, None]:
    clean = (
        f"DELETE FROM public.wa_spend_ledger WHERE month_start = '{RACE_MONTH}';"
        f"DELETE FROM public.wa_spend_alerts WHERE month_start = '{RACE_MONTH}';"
    )
    db.run(clean + _set("wa_cap_marketing_usd_micro", 22500 * 3))
    yield
    db.run(clean + _set("wa_cap_marketing_usd_micro", 15000000))


def test_a_burst_of_senders_never_overshoots_the_cap(db: PgConn, small_cap: None) -> None:
    with ThreadPoolExecutor(12) as pool:
        results = list(pool.map(lambda _: db.run(_spend("marketing")), range(24)))
    assert all(result.ok for result in results), [r.error for r in results if not r.ok]
    assert sum(json.loads(result.rows[0])["allowed"] for result in results) == 3


def test_a_second_sender_waits_for_the_first_reservation(db: PgConn) -> None:
    """Without the lock the second sender would not see the first, still open, reservation."""
    clean = (
        f"DELETE FROM public.wa_spend_ledger WHERE month_start = '{RACE_MONTH}';"
        f"DELETE FROM public.wa_spend_alerts WHERE month_start = '{RACE_MONTH}';"
    )
    db.run(clean + _set("wa_cap_marketing_usd_micro", 22500))
    try:
        with ThreadPoolExecutor(1) as pool:
            first = pool.submit(
                db.run_script, f"BEGIN; {_spend('marketing')} SELECT pg_sleep(2); COMMIT;"
            )
            time.sleep(1)
            second = db.run(_spend("marketing"))
            assert first.result().ok
        assert json.loads(second.rows[0])["reason"] == "marketing_cap"
    finally:
        db.run(clean + _set("wa_cap_marketing_usd_micro", 15000000))


def test_an_unstated_priority_is_not_treated_as_essential(db: PgConn) -> None:
    unstated = _spend("utility").replace("true", "null")
    rows = _script(db, _set("wa_cap_total_usd_micro", 4000) + _spend("utility") + unstated)
    assert rows[1]["reason"] == "budget_reached"


# --- tidy-up ------------------------------------------------------------------------------


def test_purge_removes_only_what_has_expired(db: PgConn) -> None:
    rows = _script(
        db,
        f"""
INSERT INTO public.wa_sessions (phone, last_inbound_at)
  VALUES ('{PHONE}', now()), ('+260970000008', now() - interval '8 days');
INSERT INTO public.wa_events (message_hash, received_at)
  VALUES ('{_hash()}', now()), ('{_hash()}', now() - interval '366 days');
INSERT INTO public.wa_handoffs (phone, due_at, opened_at, closed_at)
  VALUES ('{PHONE}', now(), now(), null),
         ('{PHONE}', now(), now() - interval '91 days', now()),
         ('{PHONE}', now(), now() - interval '99 days', now() - interval '91 days'),
         ('{PHONE}', now(), now() - interval '91 days', null);
SELECT public.wa_engine_purge()::text;
""",
    )
    assert rows == [{"sessions": 1, "confirmations": 0, "handoffs": 2, "events": 1}]
