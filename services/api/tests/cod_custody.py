"""Who holds the cash of a test cash order: a rider who handed it in, or the shop itself."""

from __future__ import annotations

import uuid

from tests.rls.conftest import PgConn


def _run(db: PgConn, sql: str) -> None:
    result = db.run(sql)
    assert result.ok, result.error


def deliver_by_rider(db: PgConn, order_id: str, amount_ngwee: int, *, remitted: bool = True) -> str:
    """A delivered Convergeo dispatch holding the cash, handed in unless told otherwise."""
    courier, dispatch, remittance = (str(uuid.uuid4()) for _ in range(3))
    _run(
        db,
        f"""BEGIN;
INSERT INTO public.privacy_consents (user_id, purpose, version, granted, source)
SELECT customer_id, 'delivery_partner_share', '2026-11-13', true, 'checkout'
FROM public.orders WHERE id = '{order_id}';
INSERT INTO public.courier_partners (id, name, contact_email)
VALUES ('{courier}', 'Rider {courier}', 'rider@example.test');
INSERT INTO public.dispatch_requests (
  id, order_id, courier_partner_id, status, delivered_via, delivered_at,
  cod_amount_ngwee, cod_collected_ngwee, cod_collected_method, cod_collected_at
) VALUES (
  '{dispatch}', '{order_id}', '{courier}', 'delivered', 'handover_code', now(),
  {amount_ngwee}, {amount_ngwee}, 'cash', now());
COMMIT;""",
    )
    if remitted:
        _run(
            db,
            f"""BEGIN;
INSERT INTO public.courier_remittances (id, courier_partner_id, amount_ngwee, method, reference)
VALUES ('{remittance}', '{courier}', {amount_ngwee}, 'cash_deposit', 'ref-{remittance}');
UPDATE public.dispatch_requests SET remittance_id = '{remittance}' WHERE id = '{dispatch}';
COMMIT;""",
        )
    return dispatch


def mark_sent(db: PgConn, order_id: str, *, by_shop: bool, note: str = "sent") -> None:
    """The ``shipped`` event, recorded by the shop's owner or by someone else."""
    actor = (
        "(SELECT v.owner_user_id FROM public.vendors v "
        f"JOIN public.orders o ON o.vendor_id = v.id WHERE o.id = '{order_id}')"
        if by_shop
        else "gen_random_uuid()"
    )
    _run(
        db,
        "INSERT INTO public.order_events (order_id, actor, from_status, to_status, note) "
        f"VALUES ('{order_id}', {actor}, 'packed', 'shipped', '{note}');",
    )
