"""Persist admin category AI cost / outcome rows."""

from __future__ import annotations

import logging
from typing import Any, Literal

logger = logging.getLogger(__name__)

TABLE = "admin_ai_cost_log"
Outcome = Literal["success", "failure"]
Kind = Literal["image", "text"]


def write_cost_log(
    client: Any,
    *,
    actor_id: str | None,
    kind: Kind,
    action: str,
    model: str | None,
    units: int,
    est_cost_usd_micros: int,
    outcome: Outcome,
    detail: dict[str, Any] | None = None,
) -> None:
    row = {
        "actor_id": actor_id,
        "kind": kind,
        "action": action,
        "model": model,
        "units": max(units, 0),
        "est_cost_usd_micros": max(est_cost_usd_micros, 0),
        "outcome": outcome,
        "detail": detail or {},
    }
    try:
        client.table(TABLE).insert(row).execute()
    except Exception:
        logger.warning("admin_ai_cost_log insert failed", exc_info=True)
