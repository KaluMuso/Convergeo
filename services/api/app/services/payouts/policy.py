"""Payout policy (King, 7 Dec 2026): K150 threshold, fee deducted from the payout.

All values live in ``platform_config`` (no code change to tune them). Missing or
invalid rows fall back to the defaults below; a bad value is logged, never trusted.

* ``payout_threshold_ngwee``      auto-queue a payout once released balance >= this (15000).
* ``payout_transfer_fee_ngwee``   Lenco transfer fee charged per payout (850 = K8.50).
* ``payout_fee_bearer``           ``vendor`` (default: fee deducted from the payout) or
                                  ``platform`` (platform absorbs it; used for the K17.26 test).
* ``payout_auto_enabled``         false until King says "auto-payouts on". While false the
                                  batch tick only reports who is due; each payout needs an
                                  explicit (admin/King-approved) ``/execute`` call.

``PAYOUTS_ENABLED`` (env gate) is unchanged and still applies to every send.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

THRESHOLD_KEY = "payout_threshold_ngwee"
FEE_KEY = "payout_transfer_fee_ngwee"
BEARER_KEY = "payout_fee_bearer"
AUTO_KEY = "payout_auto_enabled"
_KEYS = (THRESHOLD_KEY, FEE_KEY, BEARER_KEY, AUTO_KEY)

DEFAULT_THRESHOLD_NGWEE = 15_000
DEFAULT_FEE_NGWEE = 850
BEARER_VENDOR = "vendor"
BEARER_PLATFORM = "platform"

SNAPSHOT_FEE_KEY = "payout_fee"


@dataclass(frozen=True, slots=True)
class PayoutPolicy:
    threshold_ngwee: int = DEFAULT_THRESHOLD_NGWEE
    fee_ngwee: int = DEFAULT_FEE_NGWEE
    fee_bearer: str = BEARER_VENDOR
    auto_enabled: bool = False

    @property
    def vendor_fee_ngwee(self) -> int:
        """Fee deducted from the vendor's payout (0 when the platform absorbs it)."""
        return self.fee_ngwee if self.fee_bearer == BEARER_VENDOR else 0


def _int_value(raw: Any, key: str, default: int, *, allow_zero: bool) -> int:
    if isinstance(raw, bool):
        value: int | None = None
    elif isinstance(raw, int):
        value = raw
    elif isinstance(raw, str):
        try:
            value = int(raw.strip())
        except ValueError:
            value = None
    else:
        value = None
    if value is None or value < 0 or (value == 0 and not allow_zero):
        logger.warning("payout policy %s ignored: invalid value %r", key, raw)
        return default
    return value


def _bool_value(raw: Any) -> bool:
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        return raw.strip().lower() in {"true", "1", "on", "yes"}
    return bool(raw == 1)


def parse_policy(rows: list[dict[str, Any]]) -> PayoutPolicy:
    by_key = {str(r.get("key")): r.get("value") for r in rows if isinstance(r, dict)}
    bearer = by_key.get(BEARER_KEY, BEARER_VENDOR)
    if isinstance(bearer, str):
        bearer = bearer.strip().strip('"').lower()
    if bearer not in {BEARER_VENDOR, BEARER_PLATFORM}:
        logger.warning("payout policy %s ignored: invalid value %r", BEARER_KEY, bearer)
        bearer = BEARER_VENDOR
    return PayoutPolicy(
        threshold_ngwee=_int_value(
            by_key.get(THRESHOLD_KEY, DEFAULT_THRESHOLD_NGWEE),
            THRESHOLD_KEY,
            DEFAULT_THRESHOLD_NGWEE,
            allow_zero=False,
        ),
        fee_ngwee=_int_value(
            by_key.get(FEE_KEY, DEFAULT_FEE_NGWEE), FEE_KEY, DEFAULT_FEE_NGWEE, allow_zero=True
        ),
        fee_bearer=str(bearer),
        auto_enabled=_bool_value(by_key.get(AUTO_KEY, False)),
    )


def load_payout_policy(client: Any) -> PayoutPolicy:
    """Read the policy; any read failure falls back to the safe defaults (auto off)."""
    try:
        response = (
            client.table("platform_config").select("key, value").in_("key", list(_KEYS)).execute()
        )
    except Exception:
        logger.warning("payout policy read failed; using defaults", exc_info=True)
        return PayoutPolicy()
    data = getattr(response, "data", None)
    rows = [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []
    return parse_policy(rows)


def fee_snapshot(*, gross_ngwee: int, fee_ngwee: int) -> dict[str, Any]:
    """resolve_snapshot fragment recording the vendor-borne fee ({} when none)."""
    if fee_ngwee <= 0:
        return {}
    return {
        SNAPSHOT_FEE_KEY: {
            "bearer": BEARER_VENDOR,
            "gross_ngwee": gross_ngwee,
            "fee_ngwee": fee_ngwee,
            "net_ngwee": gross_ngwee - fee_ngwee,
        }
    }


def snapshot_fee_ngwee(snapshot: Any) -> int:
    """Vendor-borne fee recorded on a payout snapshot (0 when absent/invalid)."""
    if not isinstance(snapshot, dict):
        return 0
    fee = snapshot.get(SNAPSHOT_FEE_KEY)
    if not isinstance(fee, dict):
        return 0
    value = fee.get("fee_ngwee")
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return 0
    return value


def sent_amount_ngwee(gross_ngwee: int, snapshot: Any) -> int:
    """Amount actually transferred to the vendor: gross payout minus the recorded fee."""
    fee = snapshot_fee_ngwee(snapshot)
    return gross_ngwee - fee if 0 < fee < gross_ngwee else gross_ngwee
