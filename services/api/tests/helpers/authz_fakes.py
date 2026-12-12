"""Postgres-free fakes shared by the cross-owner authorization tests.

``RecordingClient`` is a PostgREST-shaped stand-in that

* serves rows from plain in-memory tables (``eq`` / ``neq`` / ``in_`` filters are
  honoured, every other builder method is a harmless no-op), and
* RECORDS every write (insert / update / upsert / delete / rpc) in ``writes`` so a
  test can assert that a refused request changed nothing.

``PoisonClient`` is the generic variant used by the cross-owner matrix: it knows
no tables, but every select returns one row whose columns are all "owned by
persona A", unless a filter pins the query to the *caller's* id (an owner-scoped
query), in which case the query comes back empty, exactly as Postgres would.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

WRITE_OPS = frozenset({"insert", "update", "upsert", "delete", "rpc"})


def _row_matches(row: dict[str, Any], filters: list[tuple[str, str, Any]]) -> bool:
    for op, column, value in filters:
        if op == "eq" and row.get(column) != value:
            return False
        if op == "neq" and row.get(column) == value:
            return False
        if op == "in" and row.get(column) not in value:
            return False
    return True


class RecordingQuery:
    def __init__(self, client: RecordingClient, table: str) -> None:
        self._client = client
        self._table = table
        self._filters: list[tuple[str, str, Any]] = []
        self._op = "select"
        self._payload: Any = None
        self._single = False
        self._limit: int | None = None

    # -- builder -----------------------------------------------------------
    def select(self, *_args: Any, **_kwargs: Any) -> RecordingQuery:
        return self

    def eq(self, column: str, value: Any) -> RecordingQuery:
        self._filters.append(("eq", column, value))
        return self

    def neq(self, column: str, value: Any) -> RecordingQuery:
        self._filters.append(("neq", column, value))
        return self

    def in_(self, column: str, values: Any) -> RecordingQuery:
        self._filters.append(("in", column, list(values)))
        return self

    def limit(self, count: int, *_args: Any, **_kwargs: Any) -> RecordingQuery:
        self._limit = count
        return self

    @property
    def not_(self) -> RecordingQuery:
        """``.not_.is_(...)`` negation: shape-only, the filter is not modelled."""
        return self

    def maybe_single(self) -> RecordingQuery:
        self._single = True
        return self

    def single(self) -> RecordingQuery:
        self._single = True
        return self

    def insert(self, payload: Any, *_a: Any, **_k: Any) -> RecordingQuery:
        self._op, self._payload = "insert", payload
        return self

    def update(self, payload: Any, *_a: Any, **_k: Any) -> RecordingQuery:
        self._op, self._payload = "update", payload
        return self

    def upsert(self, payload: Any, *_a: Any, **_k: Any) -> RecordingQuery:
        self._op, self._payload = "upsert", payload
        return self

    def delete(self, *_a: Any, **_k: Any) -> RecordingQuery:
        self._op = "delete"
        return self

    def __getattr__(self, name: str) -> Callable[..., RecordingQuery]:
        # order / range / gte / lte / is_ / or_ / ilike / ... : shape-only methods.
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *_a, **_k: self

    # -- execution ---------------------------------------------------------
    def execute(self) -> MagicMock:
        if self._op in WRITE_OPS:
            scoped = self._client.record_write(self._op, self._table, self._payload, self._filters)
            if scoped:
                return MagicMock(data=[], count=0)  # matched none of the caller's rows
            if self._op == "rpc" and self._table == "bump_rate_counter":
                # Rate-limit gate: always allowed, so the request reaches the handler.
                return MagicMock(data=[{"allowed": True, "retry_after_seconds": 0}], count=1)
            payload = self._payload
            if isinstance(payload, dict):
                row = {"id": str(uuid4()), **payload}
                return MagicMock(data=[row], count=1)
            return MagicMock(data=payload if isinstance(payload, list) else [], count=1)
        rows = self._client.select_rows(self._table, self._filters)
        if self._limit is not None:
            rows = rows[: self._limit]
        if self._single:
            return MagicMock(data=rows[0] if rows else None, count=len(rows))
        return MagicMock(data=rows, count=len(rows))


class RecordingClient:
    def __init__(self, tables: dict[str, list[dict[str, Any]]] | None = None) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = tables or {}
        self.writes: list[tuple[str, str, Any]] = []

    def select_rows(self, table: str, filters: list[tuple[str, str, Any]]) -> list[dict[str, Any]]:
        rows = list(self.tables.get(table, []))
        return [row for row in rows if _row_matches(row, filters)]

    def record_write(
        self, op: str, table: str, payload: Any, filters: list[tuple[str, str, Any]]
    ) -> bool:
        """Record a write; returns True when it was scoped to rows that do not exist."""
        self.writes.append((op, table, payload))
        return False

    def table(self, name: str) -> RecordingQuery:
        return RecordingQuery(self, name)

    def rpc(self, name: str, params: Any = None) -> RecordingQuery:
        query = RecordingQuery(self, name)
        query._op, query._payload = "rpc", params
        return query

    def writes_to(self, table: str) -> list[tuple[str, str, Any]]:
        return [w for w in self.writes if w[1] == table]


class _FlagRow(dict[str, Any]):
    """feature_flags row: every flag is ON, so flag-gated routes reach their handler."""

    def __missing__(self, key: str) -> Any:
        return True

    def get(self, key: str, default: Any = None) -> Any:  # noqa: ARG002
        return 100 if "percent" in key or "rollout" in key else True


class _PoisonRow(dict[str, Any]):
    """A row where every column that is read looks like it belongs to ``owner``."""

    def __init__(self, owner: str, overrides: dict[str, Any] | None = None) -> None:
        super().__init__()
        self._owner = owner
        self._overrides = overrides or {}

    def __missing__(self, key: str) -> Any:
        return self._overrides.get(key, self._owner)

    def get(self, key: str, default: Any = None) -> Any:  # noqa: ARG002
        return self._overrides.get(key, self._owner)


class PoisonClient(RecordingClient):
    """Every table holds one row owned by ``owner`` (persona A)."""

    def __init__(
        self,
        *,
        owner: str,
        caller_ids: frozenset[str],
        caller_rows: dict[str, dict[str, Any]] | None = None,
        overrides: dict[str, Any] | None = None,
    ) -> None:
        super().__init__()
        self._owner = owner
        self._caller_ids = caller_ids
        # Rows the CALLER genuinely owns, returned for queries scoped to them. Without
        # these, "load my vendor profile" comes back empty and the handler refuses at
        # that step, which would mask a missing object-vs-vendor comparison after it.
        self._caller_rows = caller_rows or {}
        # Column values (e.g. ``rail="card"``) a route needs to get past a state check.
        self._overrides = overrides
        self.scoped_writes: list[tuple[str, str, Any]] = []

    def record_write(
        self, op: str, table: str, payload: Any, filters: list[tuple[str, str, Any]]
    ) -> bool:
        """A write pinned to the caller's own id (``.eq(user_id, me)``) touches none of
        persona A's rows, so it is harmless and answered as "0 rows matched". Anything
        else (``.eq(id, X)`` alone, an insert, an rpc) is a write on A's data."""
        if op in ("update", "delete", "upsert") and any(
            f[0] == "eq" and f[2] in self._caller_ids for f in filters
        ):
            self.scoped_writes.append((op, table, payload))
            return True
        self.writes.append((op, table, payload))
        return False

    def select_rows(self, table: str, filters: list[tuple[str, str, Any]]) -> list[dict[str, Any]]:
        if table == "feature_flags":
            return [_FlagRow()]
        for op, _column, value in filters:
            if op == "eq" and value in self._caller_ids:
                row = self._caller_rows.get(table)
                if not row:
                    return []
                # The caller's own row, but only if the query's other equality filters
                # really match it (e.g. ``.eq("id", someone_elses_branch)`` must not).
                if all(row[c] == v for o, c, v in filters if o == "eq" and c in row):
                    return [dict(row)]
                return []
        return [_PoisonRow(self._owner, self._overrides)]


def make_app(
    monkeypatch: Any,
    fake: RecordingClient,
    *,
    user_id: str,
    roles: frozenset[str],
) -> Any:
    """Build the real app, authenticated as ``user_id`` (bearer ``test-token``)
    and wired to ``fake`` as the service-role client."""
    from app.deps import get_supabase_client
    from app.main import create_app

    monkeypatch.setattr(
        "app.core.auth.verify_supabase_jwt",
        lambda token, settings: {"sub": user_id, "exp": 9_999_999_999},
    )
    monkeypatch.setattr("app.core.auth._load_user_roles", lambda uid, service_client: roles)
    wrapper = MagicMock()
    wrapper.client = fake
    monkeypatch.setattr("app.deps.get_supabase_service_client", lambda: wrapper)
    monkeypatch.setattr("app.supabase_client.get_supabase_service_client", lambda: wrapper)
    app = create_app()
    app.dependency_overrides[get_supabase_client] = lambda: wrapper
    return app


AUTH = {"Authorization": "Bearer test-token"}
