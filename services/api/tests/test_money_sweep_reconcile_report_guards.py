"""Postgres-free guards for the immutable reconciliation report path.

Covers ReconciliationReportStore.append validation and RPC-envelope checks,
the legacy reader, and reconcile._resolve_source_version / _persist_report.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from app.services.payments import reconcile
from app.services.payments.reconciliation_reports import ReconciliationReportStore

DAY = date(2026, 9, 30)
CUTOFF = datetime(2026, 9, 30, 23, 59, 59, tzinfo=UTC)
SHA = "a" * 40
H = "b" * 64
FINGERPRINT = "c" * 64


class _Rpc:
    def __init__(self, data: Any) -> None:
        self._data = data

    def execute(self) -> Any:
        return SimpleNamespace(data=self._data)


class _Client:
    def __init__(self, data: Any) -> None:
        self.data = data
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def rpc(self, name: str, params: dict[str, Any]) -> _Rpc:
        self.calls.append((name, params))
        return _Rpc(self.data)


class _Service:
    def __init__(self, data: Any = None) -> None:
        self.client = _Client(data)


def _kwargs(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "account_id": "acc-1",
        "currency": "ZMW",
        "report_date": DAY,
        "cutoff_utc": CUTOFF,
        "source_version": SHA,
        "schema_version": "s1",
        "matcher_version": "m1",
        "policy_version": "p1",
        "input_hashes": {
            "account_response_sha256": H,
            "local_source_sha256": H,
            "transaction_response_sha256s": [H],
        },
        "summary": {"certifiable": False},
        "discrepancies": {},
    }
    base.update(over)
    return base


def _good_envelope(created: bool = True) -> dict[str, Any]:
    kw = _kwargs()
    return {
        "created": created,
        "report": {
            "id": "run-1",
            "provider_account_id": kw["account_id"],
            "currency": kw["currency"],
            "report_date": DAY.isoformat(),
            "cutoff_utc": CUTOFF.isoformat(),
            "source_version": SHA,
            "schema_version": "s1",
            "matcher_version": "m1",
            "policy_version": "p1",
            "input_hashes": kw["input_hashes"],
            "input_fingerprint": FINGERPRINT,
            "version_number": 1,
            "parent_id": None,
            "summary": {
                "certifiable": False,
                "run_id": "run-1",
                "input_fingerprint": FINGERPRINT,
                "version_number": 1,
                "parent_id": None,
            },
            "discrepancies": {},
        },
    }


def _append(data: Any, **over: Any) -> Any:
    store = ReconciliationReportStore(_Service(data), runtime_role="service_role")
    return store.append(**_kwargs(**over))


def test_append_happy_path_calls_rpc_once_and_returns_created() -> None:
    service = _Service(_good_envelope())
    store = ReconciliationReportStore(service, runtime_role="service_role")
    result = store.append(**_kwargs())
    assert result.created is True
    assert result.row["id"] == "run-1"
    assert [c[0] for c in service.client.calls] == ["append_reconciliation_report_version"]


def test_append_replay_reports_created_false() -> None:
    assert _append(_good_envelope(created=False)).created is False


def test_non_service_role_cannot_persist_and_makes_no_rpc() -> None:
    service = _Service(_good_envelope())
    store = ReconciliationReportStore(service, runtime_role="authenticated")
    with pytest.raises(PermissionError):
        store.append(**_kwargs())
    assert service.client.calls == []


@pytest.mark.parametrize(
    "over",
    [
        {"account_id": "  "},
        {"currency": "zmw"},
        {"currency": "ZMWW"},
        {"source_version": "abc"},
        {"source_version": "A" * 40},
        {"schema_version": " "},
        {"matcher_version": ""},
        {"policy_version": " "},
        {"cutoff_utc": datetime(2026, 9, 30, 23, 59)},
        {"cutoff_utc": datetime(2026, 10, 1, 0, 0, tzinfo=UTC)},
        {"summary": {"certifiable": True}},
        {"summary": {}},
    ],
)
def test_append_rejects_incomplete_or_certifying_binding(over: dict[str, Any]) -> None:
    service = _Service(_good_envelope())
    store = ReconciliationReportStore(service, runtime_role="service_role")
    with pytest.raises(ValueError, match="binding required"):
        store.append(**_kwargs(**over))
    assert service.client.calls == []


@pytest.mark.parametrize(
    "hashes",
    [
        {"account_response_sha256": H, "local_source_sha256": H},
        {
            "account_response_sha256": H,
            "local_source_sha256": H,
            "transaction_response_sha256s": [],
        },
        {
            "account_response_sha256": H,
            "local_source_sha256": H,
            "transaction_response_sha256s": "x",
        },
        {
            "account_response_sha256": "short",
            "local_source_sha256": H,
            "transaction_response_sha256s": [H],
        },
        {
            "account_response_sha256": H,
            "local_source_sha256": None,
            "transaction_response_sha256s": [H],
        },
        {
            "account_response_sha256": H,
            "local_source_sha256": H,
            "transaction_response_sha256s": [H, "zz"],
        },
        {
            "account_response_sha256": H,
            "local_source_sha256": H,
            "transaction_response_sha256s": [H.upper()],
        },
    ],
)
def test_append_rejects_missing_or_malformed_input_hashes(hashes: dict[str, Any]) -> None:
    service = _Service(_good_envelope())
    store = ReconciliationReportStore(service, runtime_role="service_role")
    with pytest.raises(ValueError, match="input hashes required"):
        store.append(**_kwargs(input_hashes=hashes))
    assert service.client.calls == []


@pytest.mark.parametrize(
    "data",
    [None, [], "x", {"created": "yes", "report": {}}, {"report": {}}],
)
def test_append_rejects_bad_envelope(data: Any) -> None:
    with pytest.raises(RuntimeError, match="invalid immutable report RPC envelope"):
        _append(data)


def test_append_rejects_missing_report_row() -> None:
    with pytest.raises(RuntimeError, match="returned no row"):
        _append({"created": True, "report": None})


@pytest.mark.parametrize(
    "field,value",
    [
        ("provider_account_id", "other"),
        ("currency", "USD"),
        ("report_date", "2026-09-29"),
        ("source_version", "d" * 40),
        ("schema_version", "zz"),
        ("matcher_version", "zz"),
        ("policy_version", "zz"),
        ("input_hashes", {"tampered": True}),
    ],
)
def test_append_rejects_binding_mismatch_from_rpc(field: str, value: Any) -> None:
    env = _good_envelope()
    env["report"][field] = value
    with pytest.raises(RuntimeError, match=f"binding mismatch: {field}"):
        _append(env)


@pytest.mark.parametrize("fingerprint", ["", "short", "G" * 64, None])
def test_append_rejects_missing_or_bad_fingerprint(fingerprint: Any) -> None:
    env = _good_envelope()
    env["report"]["input_fingerprint"] = fingerprint
    with pytest.raises(RuntimeError, match="identity/fingerprint missing"):
        _append(env)


def test_append_rejects_missing_report_id() -> None:
    env = _good_envelope()
    env["report"]["id"] = ""
    with pytest.raises(RuntimeError, match="identity/fingerprint missing"):
        _append(env)


def test_append_rejects_missing_or_invalid_cutoff() -> None:
    env = _good_envelope()
    del env["report"]["cutoff_utc"]
    with pytest.raises(RuntimeError, match="cutoff missing/invalid"):
        _append(env)
    env = _good_envelope()
    env["report"]["cutoff_utc"] = "not-a-date"
    with pytest.raises(RuntimeError, match="cutoff missing/invalid"):
        _append(env)


def test_append_rejects_naive_or_shifted_cutoff() -> None:
    env = _good_envelope()
    env["report"]["cutoff_utc"] = "2026-09-30T23:59:59"
    with pytest.raises(RuntimeError, match="binding mismatch: cutoff_utc"):
        _append(env)
    env = _good_envelope()
    env["report"]["cutoff_utc"] = "2026-09-30T23:59:58+00:00"
    with pytest.raises(RuntimeError, match="binding mismatch: cutoff_utc"):
        _append(env)


@pytest.mark.parametrize("number", [0, -1, True, "1", None, 1.5])
def test_append_rejects_bad_version_number(number: Any) -> None:
    env = _good_envelope()
    env["report"]["version_number"] = number
    with pytest.raises(RuntimeError, match="version missing/invalid"):
        _append(env)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: r.__setitem__("summary", None),
        lambda r: r["summary"].__setitem__("certifiable", True),
        lambda r: r["summary"].__setitem__("run_id", "other"),
        lambda r: r["summary"].__setitem__("input_fingerprint", "d" * 64),
        lambda r: r["summary"].__setitem__("version_number", 2),
        lambda r: r["summary"].__setitem__("parent_id", "p"),
        lambda r: r.__setitem__("discrepancies", None),
    ],
)
def test_append_rejects_summary_metadata_mismatch(mutate: Any) -> None:
    env = deepcopy(_good_envelope())
    mutate(env["report"])
    with pytest.raises(RuntimeError, match="metadata mismatch"):
        _append(env)


def test_legacy_reader_never_invents_binding() -> None:
    class _Q:
        def select(self, _: str) -> _Q:
            return self

        def eq(self, *_: Any) -> _Q:
            return self

        def execute(self) -> Any:
            return SimpleNamespace(data=[{"id": "old", "summary": {}}])

    service = SimpleNamespace(client=SimpleNamespace(table=lambda _n: _Q()))
    store = ReconciliationReportStore(service, runtime_role="authenticated")
    rows = store.legacy(report_date=DAY)
    assert rows == [
        {
            "provenance": "LEGACY_UNVERSIONED_ACCOUNT_UNBOUND",
            "report": {"id": "old", "summary": {}},
        }
    ]


def test_legacy_reader_rejects_non_list_response() -> None:
    class _Q:
        def select(self, _: str) -> _Q:
            return self

        def eq(self, *_: Any) -> _Q:
            return self

        def execute(self) -> Any:
            return SimpleNamespace(data=None)

    service = SimpleNamespace(client=SimpleNamespace(table=lambda _n: _Q()))
    with pytest.raises(RuntimeError, match="invalid legacy reader response"):
        ReconciliationReportStore(service, runtime_role="x").legacy(report_date=DAY)


# --- reconcile._resolve_source_version -------------------------------------


@pytest.fixture(autouse=False)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for name in ("GIT_SHA", "GITHUB_SHA", "API_IMAGE_TAG"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_explicit_source_version_is_stripped_and_validated(_clean_env: Any) -> None:
    assert reconcile._resolve_source_version(f"  {SHA}  ") == SHA
    for bad in ("abc", "A" * 40, "a" * 39, "a" * 41, ""):
        with pytest.raises(ValueError, match="full lowercase source commit SHA"):
            reconcile._resolve_source_version(bad)


def test_env_source_version_single_identity(_clean_env: Any) -> None:
    _clean_env.setenv("GIT_SHA", SHA)
    assert reconcile._resolve_source_version(None) == SHA


def test_env_agreeing_identities_accepted(_clean_env: Any) -> None:
    _clean_env.setenv("GIT_SHA", SHA)
    _clean_env.setenv("GITHUB_SHA", SHA)
    _clean_env.setenv("API_IMAGE_TAG", SHA)
    assert reconcile._resolve_source_version(None) == SHA


def test_env_conflicting_identities_rejected(_clean_env: Any) -> None:
    _clean_env.setenv("GIT_SHA", SHA)
    _clean_env.setenv("GITHUB_SHA", "d" * 40)
    with pytest.raises(ValueError, match="conflicting"):
        reconcile._resolve_source_version(None)


def test_full_sha_image_tag_conflicting_with_git_sha_rejected(_clean_env: Any) -> None:
    _clean_env.setenv("GIT_SHA", SHA)
    _clean_env.setenv("API_IMAGE_TAG", "d" * 40)
    with pytest.raises(ValueError, match="conflicting"):
        reconcile._resolve_source_version(None)


def test_no_identity_rejected(_clean_env: Any) -> None:
    with pytest.raises(ValueError, match="full lowercase"):
        reconcile._resolve_source_version(None)


@pytest.mark.parametrize("tag", ["latest", "abc1234", "sha256:" + "a" * 64])
def test_non_sha_image_tag_alone_never_identifies_source(_clean_env: Any, tag: str) -> None:
    _clean_env.setenv("API_IMAGE_TAG", tag)
    with pytest.raises(ValueError, match="full lowercase"):
        reconcile._resolve_source_version(None)


def test_non_sha_image_tag_ignored_when_real_sha_present(_clean_env: Any) -> None:
    _clean_env.setenv("GIT_SHA", SHA)
    _clean_env.setenv("API_IMAGE_TAG", "latest")
    assert reconcile._resolve_source_version(None) == SHA


def test_malformed_env_sha_rejected(_clean_env: Any) -> None:
    _clean_env.setenv("GIT_SHA", "deadbeef")
    with pytest.raises(ValueError, match="full lowercase"):
        reconcile._resolve_source_version(None)


def test_blank_env_values_are_ignored(_clean_env: Any) -> None:
    _clean_env.setenv("GIT_SHA", "   ")
    _clean_env.setenv("GITHUB_SHA", SHA)
    assert reconcile._resolve_source_version(None) == SHA


# --- reconcile._persist_report ---------------------------------------------


class _Table:
    def __init__(self, store: dict[str, Any]) -> None:
        self.store = store
        self._insert: dict[str, Any] | None = None

    def select(self, _: str) -> _Table:
        return self

    def eq(self, *_: Any) -> _Table:
        return self

    def maybe_single(self) -> _Table:
        return self

    def insert(self, row: dict[str, Any]) -> _Table:
        self._insert = row
        self.store.setdefault("inserts", []).append(row)
        return self

    def execute(self) -> Any:
        if self._insert is not None:
            return SimpleNamespace(data=self.store.get("insert_data", [self._insert]))
        return SimpleNamespace(data=self.store.get("existing"))


def _svc(store: dict[str, Any]) -> Any:
    return SimpleNamespace(client=SimpleNamespace(table=lambda _n: _Table(store)))


def _persist(store: dict[str, Any], summary: dict[str, Any]) -> tuple[str, bool]:
    return reconcile._persist_report(
        _svc(store),
        report_id="rep-new",
        report_date=DAY,
        summary=summary,
        discrepancies={},
    )


def test_persist_inserts_when_none_exists() -> None:
    store: dict[str, Any] = {}
    assert _persist(store, {"input_fingerprint": "f1"}) == ("rep-new", True)
    assert store["inserts"][0]["report_date"] == DAY.isoformat()


def test_persist_same_fingerprint_is_idempotent_and_does_not_insert() -> None:
    store: dict[str, Any] = {"existing": {"id": "rep-old", "summary": {"input_fingerprint": "f1"}}}
    assert _persist(store, {"input_fingerprint": "f1"}) == ("rep-old", False)
    assert "inserts" not in store


def test_persist_different_fingerprint_is_immutable_conflict() -> None:
    store: dict[str, Any] = {"existing": {"id": "rep-old", "summary": {"input_fingerprint": "f1"}}}
    with pytest.raises(reconcile.ImmutableReportConflict):
        _persist(store, {"input_fingerprint": "f2"})
    assert "inserts" not in store


@pytest.mark.parametrize("new_fp", [None, ""])
def test_persist_missing_new_fingerprint_never_overwrites(new_fp: Any) -> None:
    store: dict[str, Any] = {"existing": {"id": "rep-old", "summary": {"input_fingerprint": None}}}
    with pytest.raises(reconcile.ImmutableReportConflict):
        _persist(store, {"input_fingerprint": new_fp})


def test_persist_unversioned_existing_summary_is_conflict() -> None:
    store: dict[str, Any] = {"existing": {"id": "rep-old", "summary": None}}
    with pytest.raises(reconcile.ImmutableReportConflict, match="no versioned summary"):
        _persist(store, {"input_fingerprint": "f1"})


def test_persist_raises_when_insert_returns_nothing() -> None:
    store: dict[str, Any] = {"insert_data": []}
    with pytest.raises(RuntimeError, match="failed to persist"):
        _persist(store, {"input_fingerprint": "f1"})
