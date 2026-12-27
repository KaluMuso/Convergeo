"""A clip's transcode is counted once, however often its callback runs (real Postgres)."""

from __future__ import annotations

import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from unittest.mock import MagicMock

import pytest
from app.routers.webhooks_cloudinary import finish_stored_callbacks
from app.services.clips import screen, spend, state_machine
from fastapi.testclient import TestClient
from tests.rls.conftest import PgConn
from tests.test_clips_upload import (
    Store,
    _callback_body,
    _seed_screening_clip,
    _sign_callback,
    api,
    store,
)
from tests.test_release_accounting import db, db_url_env

__all__ = ["api", "db", "db_url_env", "store"]

# The ``api`` fixture replaces it for tests without a database.
_REAL_COUNT = spend.record_clip_transcode_once


def _totals(conn: PgConn) -> tuple[int, int]:
    rows = conn.run(
        "SELECT total_usd_micros, clips_transcoded FROM public.clip_spend_monthly"
        f" WHERE month_key = '{spend.current_month_key()}'"
    ).rows
    if not rows:
        return 0, 0
    micros, clips = rows[0].split("|")
    return int(micros), int(clips)


def _uncounted_clip(conn: PgConn, store: Store) -> str:
    clip_id = _seed_screening_clip(store)
    # The seeded id is fixed; forget what an earlier test counted.
    conn.run(
        "DELETE FROM public.webhook_events"
        f" WHERE provider = '{spend.TRANSCODE_MARK_PROVIDER}' AND event_id = '{clip_id}'"
    )
    return clip_id


@pytest.fixture
def config(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    monkeypatch.setattr(spend, "transcode_cost_micros", lambda _c, *, clips: 1500 * clips)
    monkeypatch.setattr(spend, "monthly_cap_usd_micros", lambda _c: 10_000_000_000)
    return MagicMock()


def test_two_callbacks_at_once_count_one_clip(
    db: PgConn, db_url_env: None, config: MagicMock
) -> None:
    clip_id = str(uuid.uuid4())
    micros, clips = _totals(db)
    with ThreadPoolExecutor(4) as pool:
        counted = list(pool.map(lambda _n: _REAL_COUNT(config, clip_id=clip_id), range(8)))
    assert sorted(counted) == [False] * 7 + [True]
    assert _totals(db) == (micros + 1500, clips + 1)

    assert _REAL_COUNT(config, clip_id=str(uuid.uuid4())) is True
    assert _totals(db) == (micros + 3000, clips + 2)


def test_different_clips_at_once_are_all_counted(
    db: PgConn, db_url_env: None, config: MagicMock
) -> None:
    micros, clips = _totals(db)
    with ThreadPoolExecutor(4) as pool:
        counted = list(
            pool.map(lambda _n: _REAL_COUNT(config, clip_id=str(uuid.uuid4())), range(8))
        )
    assert counted == [True] * 8
    assert _totals(db) == (micros + 8 * 1500, clips + 8)


def test_a_try_in_the_next_month_does_not_count_again(
    db: PgConn, db_url_env: None, config: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    clip_id = str(uuid.uuid4())
    assert _REAL_COUNT(config, clip_id=clip_id) is True
    monkeypatch.setattr(spend, "current_month_key", lambda: "2099-01")
    assert _REAL_COUNT(config, clip_id=clip_id) is False
    assert _totals(db) == (0, 0)


def test_a_count_that_failed_is_not_marked_as_done(
    db: PgConn, db_url_env: None, config: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    clip_id = str(uuid.uuid4())
    before = _totals(db)
    with monkeypatch.context() as broken:
        # The database function refuses this month key, after the mark was written.
        broken.setattr(spend, "current_month_key", lambda: "not-a-month")
        with pytest.raises(RuntimeError, match="not counted"):
            _REAL_COUNT(config, clip_id=clip_id)
    assert _totals(db) == before
    assert _REAL_COUNT(config, clip_id=clip_id) is True


def test_a_retry_after_a_broken_screening_counts_once(
    db: PgConn,
    db_url_env: None,
    config: MagicMock,
    api: TestClient,
    store: Store,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(spend, "record_clip_transcode_once", _REAL_COUNT)
    clip_id = _uncounted_clip(db, store)
    before = _totals(db)
    raw = _callback_body(clip_id=clip_id)
    real_screen = screen.apply_screen

    def broken(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("database connection lost")

    monkeypatch.setattr(screen, "apply_screen", broken)
    first = api.post("/webhooks/cloudinary", content=raw, headers=_sign_callback(raw))
    assert first.status_code == 500
    assert _totals(db) == (before[0] + 1500, before[1] + 1)

    monkeypatch.setattr(screen, "apply_screen", real_screen)
    second = api.post("/webhooks/cloudinary", content=raw, headers=_sign_callback(raw))
    assert second.status_code == 200
    assert store.rows("video_clips")[0]["status"] == state_machine.PENDING_REVIEW
    assert _totals(db) == (before[0] + 1500, before[1] + 1)


def test_a_clip_is_not_let_through_until_its_cost_is_counted(
    db: PgConn,
    db_url_env: None,
    config: MagicMock,
    api: TestClient,
    store: Store,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clip_id = _uncounted_clip(db, store)
    before = _totals(db)
    raw = _callback_body(clip_id=clip_id)

    def broken(*_args: Any, **_kwargs: Any) -> bool:
        raise RuntimeError("clip transcode was not counted: connection lost")

    monkeypatch.setattr(spend, "record_clip_transcode_once", broken)
    first = api.post("/webhooks/cloudinary", content=raw, headers=_sign_callback(raw))
    # An error answer, so Cloudinary sends it again; nothing moved on without the count.
    assert first.status_code == 500
    assert store.rows("video_clips")[0]["status"] == state_machine.SCREENING
    assert _totals(db) == before

    monkeypatch.setattr(spend, "record_clip_transcode_once", _REAL_COUNT)
    second = api.post("/webhooks/cloudinary", content=raw, headers=_sign_callback(raw))
    assert second.status_code == 200
    assert store.rows("video_clips")[0]["status"] == state_machine.PENDING_REVIEW
    assert _totals(db) == (before[0] + 1500, before[1] + 1)


def test_another_notification_after_a_broken_one_counts_once(
    db: PgConn,
    db_url_env: None,
    config: MagicMock,
    api: TestClient,
    store: Store,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(spend, "record_clip_transcode_once", _REAL_COUNT)
    clip_id = _uncounted_clip(db, store)
    before = _totals(db)

    def send(notification: str) -> int:
        body = json.loads(_callback_body(clip_id=clip_id))
        raw = json.dumps({**body, "notification_id": notification}).encode()
        reply = api.post("/webhooks/cloudinary", content=raw, headers=_sign_callback(raw))
        return int(reply.status_code)

    def broken(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("database connection lost")

    with monkeypatch.context() as patched:
        patched.setattr(screen, "apply_screen", broken)
        assert send("first") == 500
    assert send("second") == 200
    assert store.rows("video_clips")[0]["status"] == state_machine.PENDING_REVIEW
    assert _totals(db) == (before[0] + 1500, before[1] + 1)


def test_a_count_lost_in_every_try_is_finished_by_a_later_run(
    db: PgConn,
    db_url_env: None,
    config: MagicMock,
    api: TestClient,
    store: Store,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clip_id = _uncounted_clip(db, store)
    before = _totals(db)
    raw = _callback_body(clip_id=clip_id)

    def broken(*_args: Any, **_kwargs: Any) -> bool:
        raise RuntimeError("clip transcode was not counted: connection lost")

    monkeypatch.setattr(spend, "record_clip_transcode_once", broken)
    # The first message and Cloudinary's three retries all fail; nothing comes after that.
    for _ in range(4):
        reply = api.post("/webhooks/cloudinary", content=raw, headers=_sign_callback(raw))
        assert reply.status_code == 500
    # An admin rejects the stuck clip before the later run: the cost is still owed.
    store.rows("video_clips")[0]["status"] = state_machine.REJECTED
    store.rows("webhook_events")[0]["created_at"] = "2026-01-01T00:00:00+00:00"
    assert finish_stored_callbacks(store) == {"scanned": 1, "finished": 0, "failed": 1}
    assert _totals(db) == before

    monkeypatch.setattr(spend, "record_clip_transcode_once", _REAL_COUNT)
    with ThreadPoolExecutor(2) as pool:  # two runs at once
        list(pool.map(lambda _n: finish_stored_callbacks(store), range(2)))
    assert store.rows("video_clips")[0]["status"] == state_machine.REJECTED
    assert _totals(db) == (before[0] + 1500, before[1] + 1)
    assert finish_stored_callbacks(store)["scanned"] == 0


@pytest.mark.parametrize("fault", [{"duration": 9999.0}, {"include_480": False}])
def test_a_rejected_clip_is_counted_once(
    db: PgConn,
    db_url_env: None,
    config: MagicMock,
    api: TestClient,
    store: Store,
    monkeypatch: pytest.MonkeyPatch,
    fault: dict[str, Any],
) -> None:
    monkeypatch.setattr(spend, "record_clip_transcode_once", _REAL_COUNT)
    clip_id = _uncounted_clip(db, store)
    before = _totals(db)
    raw = _callback_body(clip_id=clip_id, **fault)
    for _ in range(2):
        reply = api.post("/webhooks/cloudinary", content=raw, headers=_sign_callback(raw))
        assert reply.status_code == 200
    assert store.rows("video_clips")[0]["status"] == state_machine.REJECTED
    assert _totals(db) == (before[0] + 1500, before[1] + 1)
