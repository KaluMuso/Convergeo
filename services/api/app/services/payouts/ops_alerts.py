"""Ops alert when a payout send is refused after a hold (no new channel).

Same convention as ``app.services.payments.ops_alerts``: a structured ``alert``
log field at ERROR level for the ops pipeline, plus one deduped admin-visible
``audit_log`` row per payout. ``notification_outbox`` is not used: there is no
configured admin recipient, and the vendor ``payout_held`` template would tell
the vendor a name mismatch happened, which is not what occurred here.
Failures are logged, never swallowed, and never change the send decision.
"""

from __future__ import annotations

import logging
from typing import Any

from app.services.payments.state import SYSTEM_ACTOR_ID

logger = logging.getLogger(__name__)

DESTINATION_CHANGED_ACTION = "payout.destination_changed_after_hold"
DESTINATION_CHANGED_ALERT = "payout_destination_changed_after_hold"


def alert_destination_changed_after_hold(
    client: Any,
    *,
    payout_id: str,
    vendor_id: str,
    amount_ngwee: int,
    actor_id: str,
) -> None:
    """Structured alert + one deduped audit_log row; admin must cancel and recreate."""
    detail = {"payout_id": payout_id, "vendor_id": vendor_id, "amount_ngwee": amount_ngwee}
    logger.error(
        "payout send refused: destination changed after name-check hold; "
        "cancel and recreate the payout",
        extra={"alert": DESTINATION_CHANGED_ALERT, **detail},
    )
    try:
        existing = (
            client.table("audit_log")
            .select("id")
            .eq("entity_type", "payout")
            .eq("entity_id", payout_id)
            .eq("action", DESTINATION_CHANGED_ACTION)
            .execute()
        )
        if getattr(existing, "data", None):
            return
        client.table("audit_log").insert(
            {
                "actor": actor_id,
                "action": DESTINATION_CHANGED_ACTION,
                "entity_type": "payout",
                "entity_id": payout_id,
                "before": None,
                "after": {**detail, "needs_review": True},
            }
        ).execute()
    except Exception:
        logger.exception("destination-changed audit_log write failed for payout %s", payout_id)


FEE_SHORTFALL_ACTION = "payout.balance_not_above_fee"
FEE_SHORTFALL_ALERT = "payout_balance_not_above_fee"


def alert_balance_not_above_fee(
    client: Any,
    *,
    vendor_id: str,
    balance_ngwee: int,
    fee_ngwee: int,
) -> None:
    """Offboarding vendor whose released balance does not exceed the transfer fee.

    Nothing is sent: the balance stays owed to the vendor and admin is flagged via an
    ERROR ``alert`` log plus one audit_log row per (vendor, balance) so repeated
    attempts do not spam. Failures are logged, never raised.
    """
    detail = {"vendor_id": vendor_id, "balance_ngwee": balance_ngwee, "fee_ngwee": fee_ngwee}
    logger.error(
        "offboarding payout skipped: balance does not exceed transfer fee; "
        "balance stays owed, admin follow-up needed",
        extra={"alert": FEE_SHORTFALL_ALERT, **detail},
    )
    try:
        existing = (
            client.table("audit_log")
            .select("id")
            .eq("entity_type", "vendor")
            .eq("entity_id", vendor_id)
            .eq("action", FEE_SHORTFALL_ACTION)
            .eq("after->>balance_ngwee", str(balance_ngwee))
            .execute()
        )
        if getattr(existing, "data", None):
            return
        client.table("audit_log").insert(
            {
                "actor": SYSTEM_ACTOR_ID,
                "action": FEE_SHORTFALL_ACTION,
                "entity_type": "vendor",
                "entity_id": vendor_id,
                "before": None,
                "after": {**detail, "needs_review": True},
            }
        ).execute()
    except Exception:
        logger.exception("fee-shortfall audit_log write failed for vendor %s", vendor_id)
