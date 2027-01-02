"""What a customer sends for a review report, and how the API saves a service review.

Everything runs in transactions that are rolled back, as a login that is not the table
owner, because the checks step aside for the owner.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from tests.rls.conftest import PERSONA_UIDS, Persona, PgConn, SqlResult

CUSTOMER = PERSONA_UIDS[Persona.CUSTOMER]
OTHER = PERSONA_UIDS[Persona.OTHER_CUSTOMER]
SHOP = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
OTHER_SHOP = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
REVIEW = "ba5eba11-0000-0000-0000-00000000f1a6"
HIDDEN_REVIEW = "ba5eba11-0000-0000-0000-00000000f1a7"
OPEN_JOB = "f1000000-0000-0000-0000-000000000001"
DONE_JOB = "f1000000-0000-0000-0000-000000000002"


def _as(db: PgConn, setup: str, role: str, claims: dict[str, str], sql: str) -> SqlResult:
    return db.run_script(
        f"""
        begin;
        {setup}
        grant anon, authenticated, service_role to vergeo_rls_tester;
        set local session authorization vergeo_rls_tester;
        set local role {role};
        set local request.jwt.claims = '{json.dumps(claims)}';
        {sql}
        rollback;
        """
    )


def _report(db: PgConn, order_item_ids: tuple[str, str], sql: str) -> SqlResult:
    setup = f"""
        set local session_replication_role = replica;
        delete from public.reviews where order_item_id in {order_item_ids};
        insert into public.reviews (id, order_item_id, rating, body, status) values
          ('{REVIEW}', '{order_item_ids[0]}', 1, 'poor', 'published'),
          ('{HIDDEN_REVIEW}', '{order_item_ids[1]}', 1, 'poor', 'removed');
        set local session_replication_role = origin;
    """
    claims = {"sub": str(CUSTOMER), "role": "authenticated", "aal": "aal1"}
    return _as(db, setup, "authenticated", claims, sql)


def _insert(**overrides: str) -> str:
    row = {
        "entity_type": "review",
        "entity_id": REVIEW,
        "reason": "spam",
        "reporter_user_id": str(CUSTOMER),
    } | overrides
    values = ", ".join(f"'{value}'" for value in row.values())
    return f"insert into public.flags ({', '.join(row)}) values ({values});"


@pytest.fixture
def items(db: PgConn) -> tuple[str, str]:
    rows = db.run("select id from public.order_items order by id limit 2").rows
    return rows[0], rows[1]


def test_a_customer_reports_a_published_review_once(db: PgConn, items: tuple[str, str]) -> None:
    once = _report(db, items, _insert())
    assert once.ok, once.error
    twice = _report(db, items, _insert() + _insert(reason="abuse"))
    assert not twice.ok
    assert twice.sqlstate == "23505" or "duplicate key" in (twice.error or "")


@pytest.mark.parametrize(
    "overrides",
    [
        {"entity_type": "listing"},
        {"entity_type": "prohibited", "entity_id": SHOP},
        {"entity_id": "ba5eba11-0000-0000-0000-00000000dead"},
        {"entity_id": HIDDEN_REVIEW},
        {"reason": "   "},
        {"reason": "\n\t"},
        {"reason": " " * 600 + "x"},
        {"reason": "x" * 501},
        {"reporter_user_id": str(OTHER)},
    ],
)
def test_other_reports_are_refused(
    db: PgConn, items: tuple[str, str], overrides: dict[str, str]
) -> None:
    result = _report(db, items, _insert(**overrides))
    assert not result.ok
    assert "row-level security" in (result.error or ""), result.error


@pytest.mark.parametrize(
    "overrides", [{"status": "actioned"}, {"created_at": "2020-01-01"}, {"id": REVIEW}]
)
def test_the_database_sets_the_rest(
    db: PgConn, items: tuple[str, str], overrides: dict[str, str]
) -> None:
    result = _report(db, items, _insert(**overrides))
    assert not result.ok and "permission denied" in (result.error or ""), result.error


def _service_review(db: PgConn, role: str, claims: dict[str, str], **overrides: str) -> SqlResult:
    row = {
        "job_id": DONE_JOB,
        "provider_vendor_id": SHOP,
        "customer_id": str(CUSTOMER),
        "rating": "5",
    } | overrides
    values = ", ".join(f"'{value}'" for value in row.values())
    grant = "grant insert on public.service_reviews to authenticated;"
    sql = f"insert into public.service_reviews ({', '.join(row)}) values ({values});"
    return _as(db, grant, role, claims, sql)


def test_the_api_saves_a_service_review(db: PgConn) -> None:
    result = _service_review(db, "service_role", {"role": "service_role"})
    assert result.ok, result.error


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"customer_id": str(OTHER)}, "customer_id must match"),
        ({"provider_vendor_id": OTHER_SHOP}, "provider must match"),
        ({"job_id": OPEN_JOB}, "provider must match"),
    ],
)
def test_the_api_cannot_save_a_mismatched_service_review(
    db: PgConn, overrides: dict[str, Any], message: str
) -> None:
    result = _service_review(db, "service_role", {"role": "service_role"}, **overrides)
    assert not result.ok and message in (result.error or ""), result.error


def test_the_api_waits_for_the_service_order_to_be_completed(db: PgConn) -> None:
    sql = (
        "insert into public.service_reviews (job_id, provider_vendor_id, customer_id, rating) "
        f"values ('{DONE_JOB}', '{SHOP}', '{CUSTOMER}', 5);"
    )
    setup = f"""
        set local session_replication_role = replica;
        update public.orders set status = 'confirmed' where id in (
          select oi.order_id from public.order_items oi
          join public.order_item_services ois on ois.order_item_id = oi.id
          where ois.job_id = '{DONE_JOB}'
        );
        set local session_replication_role = origin;
    """
    result = _as(db, setup, "service_role", {"role": "service_role"}, sql)
    assert not result.ok and "requires a completed service order" in (result.error or ""), (
        result.error
    )


def test_another_customer_is_still_refused_by_the_engagement_check(db: PgConn) -> None:
    claims = {"sub": str(OTHER), "role": "authenticated", "aal": "aal1"}
    result = _service_review(db, "authenticated", claims)
    assert not result.ok and "author must be the job customer" in (result.error or ""), result.error
