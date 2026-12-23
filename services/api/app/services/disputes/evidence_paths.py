"""Validate dispute evidence object keys against their owning order."""

from __future__ import annotations

import re

_ORDER_EVIDENCE_PATH = re.compile(
    r"^orders/(?P<customer_id>[0-9a-fA-F-]{36})/(?P<order_id>[0-9a-fA-F-]{36})/"
    r"(?:evidence|vendor-evidence)-[0-9]+\.[a-z0-9]+$"
)


def order_dispute_evidence_path_matches(
    *,
    order_id: str,
    customer_id: str,
    path: str,
) -> bool:
    normalized = path.replace("\\", "/").strip()
    match = _ORDER_EVIDENCE_PATH.fullmatch(normalized)
    if match is None:
        return False
    return match.group("order_id") == order_id and match.group("customer_id") == customer_id
