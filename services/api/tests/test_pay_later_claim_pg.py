"""Real-Postgres checks of claim_payable_payment with ``pay_later`` on, off and missing."""

from __future__ import annotations

import json
import threading
import uuid
from collections.abc import Generator

import pytest
from tests.rls.conftest import PgConn
from tests.test_order_jobs import (  # noqa: F401  (fixtures)
    CUSTOMER_ID,
    GROSS_NGEWEE,
    _insert_order,
    db,
    db_url_env,
)

pytestmark = pytest.mark.usefixtures("db_url_env")

CONFIRMED_FAILED = '{"terminal_provider_failure": "true"}'


def _rows(db: PgConn, sql: str) -> list[str]:  # noqa: F811
    result = db.run(sql)
    assert result.ok, result.error
    return result.rows


@pytest.fixture(autouse=True)
def _restore_flag(db: PgConn) -> Generator[None, None, None]:  # noqa: F811
    yield
    _set_flag(db, False)


def _set_flag(db: PgConn, state: bool | None) -> None:  # noqa: F811
    _rows(db, "delete from public.feature_flags where flag = 'pay_later'")
    if state is not None:
        _rows(
            db,
            "insert into public.feature_flags (flag, enabled) "
            f"values ('pay_later', {str(state).lower()})",
        )


def _unpaid_order(db: PgConn) -> str:  # noqa: F811
    group_id = str(uuid.uuid4())
    _insert_order(db, order_id=str(uuid.uuid4()), group_id=group_id, status="placed")
    _rows(db, f"update public.checkout_groups set status = 'pending' where id = '{group_id}'")
    return group_id


def _attempt(db: PgConn, group_id: str, status: str, raw: str = "{}") -> None:  # noqa: F811
    payment_id = str(uuid.uuid4())
    _rows(
        db,
        "insert into public.payments (id, checkout_group_id, provider, rail, lenco_reference, "
        f"amount_ngwee, status, raw) values ('{payment_id}', '{group_id}', 'lenco', 'mtn', "
        f"'pay-{payment_id}', {GROSS_NGEWEE}, '{status}', '{raw}'::jsonb)",
    )


def _claim(db: PgConn, group_id: str) -> str:  # noqa: F811
    payment_id = str(uuid.uuid4())
    row = _rows(
        db,
        f"select public.claim_payable_payment('{group_id}', '{CUSTOMER_ID}', '{payment_id}', "
        f"'mtn', 'pay-{payment_id}', '{{}}'::jsonb)",
    )[-1]
    return str(json.loads(row)["result"])


@pytest.mark.parametrize("flag", [False, None])
def test_off_or_missing_a_cancelled_attempt_still_blocks(
    db: PgConn,  # noqa: F811
    flag: bool | None,
) -> None:
    _set_flag(db, flag)
    group_id = _unpaid_order(db)
    _attempt(db, group_id, "cancelled")
    assert _claim(db, group_id) == "unresolved_attempt"


@pytest.mark.parametrize("flag", [False, True])
@pytest.mark.parametrize(
    ("status", "raw", "expected"),
    [
        ("failed", CONFIRMED_FAILED, "claimed"),
        ("failed", "{}", "unresolved_attempt"),
        ("expired", "{}", "unresolved_attempt"),
        ("initiated", "{}", "unresolved_attempt"),
        ("ussd_pushed", "{}", "unresolved_attempt"),
        ("pay_offline", "{}", "unresolved_attempt"),
        ("success", "{}", "unresolved_attempt"),
    ],
)
def test_every_other_attempt_is_judged_the_same_with_the_flag_on_or_off(
    db: PgConn,  # noqa: F811
    flag: bool,
    status: str,
    raw: str,
    expected: str,
) -> None:
    _set_flag(db, flag)
    group_id = _unpaid_order(db)
    _attempt(db, group_id, status, raw)
    assert _claim(db, group_id) == expected


def test_with_the_flag_on_simultaneous_retries_start_one_payment(db: PgConn) -> None:  # noqa: F811
    _set_flag(db, True)
    group_id = _unpaid_order(db)
    _attempt(db, group_id, "cancelled")
    results: list[str] = []
    threads = [
        threading.Thread(target=lambda: results.append(_claim(db, group_id))) for _ in range(5)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == ["claimed", *["unresolved_attempt"] * 4]
