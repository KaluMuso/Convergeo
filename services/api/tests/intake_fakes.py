"""In-memory stand-in for ``sessions._attach_message``, for tests that use fake tables."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.services.intake import sessions


def in_memory_attach(store: Any) -> Callable[..., tuple[str, bool]]:
    """The real step is SQL and is tested on Postgres in test_intake_same_message_pg.py.

    ``store`` is a fake service client with ``rows(name)`` and ``client.table(name)``.
    """

    def attach(
        sender: sessions.VerifiedSender,
        *,
        provider_message_id: str,
        kind: str,
        raw_excerpt: str | None,
    ) -> tuple[str, bool]:
        for message in store.rows("intake_messages"):
            if message["provider_message_id"] == provider_message_id:
                return message["session_id"], False
        waiting = [
            s
            for s in store.rows("intake_sessions")
            if s["vendor_id"] == sender.vendor_id and s["status"] in ("collecting", "needs_details")
        ]
        if not waiting:
            new = {
                "vendor_id": sender.vendor_id,
                "binding_id": sender.binding_id,
                "status": "collecting",
            }
            waiting = store.client.table("intake_sessions").insert(new).execute().data
        store.client.table("intake_messages").insert(
            {
                "session_id": waiting[0]["id"],
                "provider_message_id": provider_message_id,
                "kind": kind,
                "raw_excerpt": raw_excerpt,
            }
        ).execute()
        return waiting[0]["id"], True

    return attach
