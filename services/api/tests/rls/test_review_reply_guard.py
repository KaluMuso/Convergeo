"""Reviews are written only through the API, for shops and admins alike.

The API owns replies and moderation (service_role). The 0060 column guard stays in the
database as a second lock behind the missing privilege.

DB-backed (mirrors the RLS matrix harness); skips when Postgres is unavailable.
"""

from __future__ import annotations

from typing import Any

from tests.rls.conftest import PgConn, RoleSession, browser_privilege

REVIEW_ID = "ba5eba11-0000-0000-0000-000000000001"


def _seed_review(db: PgConn, *, order_item_id: str) -> None:
    # Seed as the connecting role with replica mode so the verified-purchase
    # BEFORE INSERT trigger does not reject fixture order_items that are not yet
    # delivered/completed. RLS is still bypassed by the table owner.
    result = db.run(
        f"""
BEGIN;
SET LOCAL session_replication_role = replica;
DELETE FROM public.reviews WHERE order_item_id = '{order_item_id}';
DELETE FROM public.reviews WHERE id = '{REVIEW_ID}';
INSERT INTO public.reviews (id, order_item_id, rating, body, status)
VALUES ('{REVIEW_ID}', '{order_item_id}', 1, 'poor', 'published');
COMMIT;
"""
    )
    assert result.ok, f"seed failed: {result.error}"


def _cleanup(db: PgConn) -> None:
    db.run(f"BEGIN; DELETE FROM public.reviews WHERE id = '{REVIEW_ID}'; COMMIT;")


def _rating(db: PgConn) -> str | None:
    result = db.run(f"SELECT rating::text FROM public.reviews WHERE id = '{REVIEW_ID}'")
    return result.rows[0] if result.ok and result.rows else None


def test_reviews_cannot_be_written_directly(
    db: PgConn,
    as_vendor: RoleSession,
    as_admin: RoleSession,
    fixture_ids: dict[str, Any],
) -> None:
    order_item_id = fixture_ids["order_items"]["paid"]  # phone_a -> vendor_a (VENDOR persona)
    _seed_review(db, order_item_id=order_item_id)
    try:
        for session in (as_vendor, as_admin):
            for change in ("rating = 5", "status = 'removed'", "vendor_reply = 'Thanks'"):
                attempt = session.execute(
                    f"UPDATE public.reviews SET {change} WHERE id = '{REVIEW_ID}'"
                )
                assert not attempt.ok
                assert "permission denied" in (attempt.error or ""), attempt.error
        assert _rating(db) == "1"

        # The guard behind the missing privilege refuses a rewrite by itself.
        with browser_privilege(db, "UPDATE", "reviews"):
            for change in ("rating = 5", "status = 'removed'"):
                guarded = as_vendor.execute(
                    f"UPDATE public.reviews SET {change} WHERE id = '{REVIEW_ID}'"
                )
                assert not guarded.ok
                assert "vendor_reply" in (guarded.error or ""), guarded.error
        assert _rating(db) == "1"
    finally:
        _cleanup(db)
