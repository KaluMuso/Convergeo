"""A bound vendor number stops working when the phone or the shop owner changes."""

from __future__ import annotations

import uuid

from tests.rls.conftest import PgConn

# Each script runs in one transaction and rolls back, so the seed is untouched.
_SETUP = """
BEGIN;
-- Give the owner the number first: seed or earlier tests may leave it empty.
UPDATE public.profiles SET phone = '+260970000001'
WHERE id = (SELECT v.owner_user_id FROM public.vendors v ORDER BY v.id LIMIT 1);
INSERT INTO public.whatsapp_vendor_numbers (vendor_id, phone, bound_by)
SELECT v.id, '+260970000001', v.owner_user_id FROM public.vendors v ORDER BY v.id LIMIT 1;
INSERT INTO public.whatsapp_pending_actions
  (vendor_id, phone, source_message_id, code, action, expires_at)
SELECT vendor_id, phone, '{mid}', '1234', 'stock', now() + interval '5 minutes'
FROM public.whatsapp_vendor_numbers WHERE phone = '+260970000001';
"""
_OWNER = (
    "(SELECT v.owner_user_id FROM public.vendors v JOIN public.whatsapp_vendor_numbers n "
    "ON n.vendor_id = v.id WHERE n.phone = '+260970000001')"
)
_REPORT = """
SELECT coalesce(
  (SELECT revoked_reason FROM public.whatsapp_vendor_numbers WHERE phone = '+260970000001'),
  CASE WHEN EXISTS (SELECT 1 FROM public.whatsapp_vendor_numbers WHERE phone = '+260970000001')
       THEN 'live' ELSE 'erased' END
) || ':' || (
  SELECT count(*) FROM public.whatsapp_pending_actions WHERE source_message_id = '{mid}'
);
"""


def _after(db: PgConn, change: str) -> str:
    mid = f"wamid.{uuid.uuid4().hex}"
    script = _SETUP.format(mid=mid) + change + _REPORT.format(mid=mid) + "ROLLBACK;"
    result = db.run(script)
    assert result.ok, result.error
    return next(row for row in reversed(result.rows) if ":" in row)


def test_binding_is_live_until_something_changes(db: PgConn) -> None:
    assert _after(db, "") == "live:1"


def test_changed_owner_phone_revokes_and_drops_pending(db: PgConn) -> None:
    change = f"UPDATE public.profiles SET phone = '+260970000002' WHERE id = {_OWNER};"
    assert _after(db, change) == "phone_changed:0"


def test_removed_owner_phone_erases_the_number(db: PgConn) -> None:
    change = f"UPDATE public.profiles SET phone = NULL WHERE id = {_OWNER};"
    assert _after(db, change) == "erased:0"


def test_new_shop_owner_revokes_and_drops_pending(db: PgConn) -> None:
    change = (
        "UPDATE public.vendors SET owner_user_id = (SELECT p.id FROM public.profiles p "
        "WHERE NOT EXISTS (SELECT 1 FROM public.vendors x WHERE x.owner_user_id = p.id) "
        "LIMIT 1) WHERE id = (SELECT vendor_id FROM public.whatsapp_vendor_numbers "
        "WHERE phone = '+260970000001');"
    )
    assert _after(db, change) == "owner_changed:0"
