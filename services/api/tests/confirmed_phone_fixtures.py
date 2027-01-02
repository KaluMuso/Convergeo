"""Stands in for ``auth.users``: the number an owner has confirmed by SMS code."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any


class ConfirmedPhones:
    """Serves ``auth_users`` when a test sets them, else each profile's number as confirmed.

    Supabase Auth stores the number without its plus sign, so this does too.
    """

    def __init__(self, tables: dict[str, list[dict[str, Any]]]) -> None:
        self._tables = tables
        self.admin = self

    def get_user_by_id(self, user_id: str) -> SimpleNamespace:
        for row in self._tables.get("auth_users", self._tables.get("profiles", [])):
            if str(row["id"]) == user_id:
                return SimpleNamespace(
                    user=SimpleNamespace(
                        phone=str(row["phone"]).lstrip("+"),
                        phone_confirmed_at=row.get("phone_confirmed_at", "2026-12-01T00:00:00Z"),
                    )
                )
        return SimpleNamespace(user=None)
