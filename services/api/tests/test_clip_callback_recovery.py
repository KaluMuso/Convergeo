"""A verified Cloudinary callback whose work broke is finished later, without Cloudinary."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from app.routers.webhooks_cloudinary import finish_stored_callbacks
from app.services.clips import screen, spend, state_machine
from fastapi.testclient import TestClient
from tests.test_clips_upload import (
    Store,
    _callback_body,
    _seed_screening_clip,
    _sign_callback,
    api,
    store,
)

__all__ = ["api", "store"]

NOTHING = {"scanned": 0, "finished": 0, "failed": 0}
_REAL_SCREEN = screen.apply_screen


def _send(api: TestClient, clip_id: str) -> int:
    body = json.loads(_callback_body(clip_id=clip_id))
    raw = json.dumps({**body, "notification_id": f"notification-{clip_id}"}).encode()
    reply = api.post("/webhooks/cloudinary", content=raw, headers=_sign_callback(raw))
    return int(reply.status_code)


def _break_screen(monkeypatch: pytest.MonkeyPatch, *clip_ids: str) -> None:
    def patched(service: Any, *, clip_id: str, **kwargs: Any) -> Any:
        if clip_id in clip_ids:
            raise RuntimeError("database connection lost")
        return _REAL_SCREEN(service, clip_id=clip_id, **kwargs)

    monkeypatch.setattr(screen, "apply_screen", patched)


def _age(store: Store, minutes: int = 31) -> None:
    then = (datetime.now(UTC) - timedelta(minutes=minutes)).isoformat()
    for row in store.rows("webhook_events"):
        row["created_at"] = then


def _status(store: Store, clip_id: str) -> str:
    return next(str(r["status"]) for r in store.rows("video_clips") if r["id"] == clip_id)


def test_a_broken_callback_is_finished_after_the_retries_stop(
    api: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    clip_id = _seed_screening_clip(store)
    _break_screen(monkeypatch, clip_id)
    assert [_send(api, clip_id) for _ in range(4)] == [500] * 4
    _break_screen(monkeypatch)

    _age(store, minutes=29)  # Cloudinary may still try again itself
    assert finish_stored_callbacks(store) == NOTHING
    _age(store)
    assert finish_stored_callbacks(store) == {"scanned": 1, "finished": 1, "failed": 0}
    assert _status(store, clip_id) == state_machine.PENDING_REVIEW
    assert store.rows("video_clips")[0]["renditions"].keys() == {"480p", "720p"}
    assert store.rows("webhook_events")[0]["raw"] == {}  # not kept once it is done
    assert finish_stored_callbacks(store) == NOTHING


def test_a_finished_callback_is_not_run_again(api: TestClient, store: Store) -> None:
    assert _send(api, _seed_screening_clip(store)) == 200
    _age(store)
    assert finish_stored_callbacks(store) == NOTHING


def test_one_broken_callback_does_not_stop_the_others(
    api: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    clips = [_seed_screening_clip(store, f"clip-{n}") for n in range(3)]
    _break_screen(monkeypatch, *clips)
    assert [_send(api, clip) for clip in clips] == [500] * 3
    _age(store)
    _break_screen(monkeypatch, clips[0])
    assert finish_stored_callbacks(store) == {"scanned": 3, "finished": 2, "failed": 1}
    assert [_status(store, c) for c in clips] == [
        state_machine.SCREENING,
        state_machine.PENDING_REVIEW,
        state_machine.PENDING_REVIEW,
    ]
    _break_screen(monkeypatch)
    assert finish_stored_callbacks(store) == {"scanned": 1, "finished": 1, "failed": 0}


def test_the_upload_notice_never_stands_in_for_the_transcode_notice(
    api: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    clip_id = _seed_screening_clip(store)
    body = {**json.loads(_callback_body(clip_id=clip_id)), "asset_id": "asset-1", "secret": "x"}
    body.pop("notification_id", None)
    _break_screen(monkeypatch, clip_id)
    for kind in ("upload", "eager"):
        raw = json.dumps({**body, "notification_type": kind}).encode()
        reply = api.post("/webhooks/cloudinary", content=raw, headers=_sign_callback(raw))
        assert reply.status_code == 500
    events = store.rows("webhook_events")
    assert [row["event_id"] for row in events] == ["asset-1:upload", "asset-1:eager"]
    # Only what the work needs is stored.
    assert all(row["raw"]["payload"].keys() == {"duration", "eager"} for row in events)


def test_a_deleted_clip_and_an_old_empty_claim_do_not_block_the_run(
    api: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    clip_id = _seed_screening_clip(store)
    _break_screen(monkeypatch, clip_id)
    assert _send(api, clip_id) == 500
    store.rows("video_clips").clear()
    counted: list[str] = []
    monkeypatch.setattr(
        spend, "record_clip_transcode_once", lambda _c, *, clip_id: counted.append(clip_id)
    )
    # Claims written before callbacks were stored have an empty ``raw``.
    store.client.table("webhook_events").insert(
        {"provider": "cloudinary", "event_id": "old", "raw": {}}
    ).execute()
    _age(store)
    assert finish_stored_callbacks(store) == {"scanned": 1, "finished": 1, "failed": 0}
    assert counted == [clip_id]  # the clip is gone, its cost is not
    assert finish_stored_callbacks(store) == NOTHING


def test_the_route_needs_the_internal_token(
    api: TestClient, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("INTERNAL_SWEEPERS_TOKEN", "t" * 40)
    monkeypatch.setattr("app.routers.internal_sweepers.get_supabase_client", lambda: iter([store]))
    path = "/internal/sweepers/clip-callbacks"
    assert api.post(path).status_code == 401
    assert api.post(path, headers={"X-Internal-Token": "wrong"}).status_code == 401
    reply = api.post(path, headers={"X-Internal-Token": "t" * 40})
    assert (reply.status_code, reply.json()) == (200, NOTHING)
