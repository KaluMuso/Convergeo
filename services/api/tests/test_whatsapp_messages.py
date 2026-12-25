"""The WhatsApp webhook's own replies: their text ships with the API and is safe to send."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from app.routers.webhooks_whatsapp import _resolve_compliance_message
from app.services.whatsapp import messages
from app.services.whatsapp_inbound import _text
from scripts.sync_whatsapp_messages import build_snapshot, render

APP_DIR = Path(messages.__file__).resolve().parents[2]


def test_the_snapshot_matches_the_catalog() -> None:
    assert messages._PATH.read_text("utf-8") == render(build_snapshot()), (
        "run: uv run python scripts/sync_whatsapp_messages.py"
    )


def test_the_text_lives_inside_the_app_folder_the_image_ships() -> None:
    assert messages._PATH.is_relative_to(APP_DIR)


@pytest.mark.parametrize("kind", ["stop", "start"])
@pytest.mark.parametrize("locale", ["bem", "nya", "sw", ""])
def test_languages_without_checked_text_get_english(locale: str, kind: Any) -> None:
    assert _resolve_compliance_message(locale, kind=kind) == _resolve_compliance_message(
        "en", kind=kind
    )
    load = messages.load_whatsapp_messages
    assert _text(load, locale, "noOrders") == _text(load, "en", "noOrders") != ""


def test_a_language_with_checked_text_keeps_it() -> None:
    french, locale = _resolve_compliance_message("fr", kind="stop")
    assert locale == "fr"
    assert french and french != _resolve_compliance_message("en", kind="stop")[0]


def test_a_broken_snapshot_is_reported_and_never_raises(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    broken = tmp_path / "whatsapp_messages.json"
    broken.write_text("{", encoding="utf-8")
    monkeypatch.setattr(messages, "_PATH", broken)
    messages._snapshot.cache_clear()
    try:
        assert messages.load_whatsapp_messages("en") == {}
    finally:
        messages._snapshot.cache_clear()
    assert "whatsapp.messages_unreadable" in caplog.text


def test_text_waiting_for_a_language_check_is_never_shipped(tmp_path: Path) -> None:
    for locale in ("en", "fr", "zh"):
        (tmp_path / locale).mkdir()
        (tmp_path / locale / "notifications.json").write_text(
            json.dumps(
                {
                    "compliance": {"stopConfirmation": "⚠ draft", "startConfirmation": "ok"},
                    "inbound": {"orderStatus": {"placed": " ⚠ draft", "ready": "ok"}},
                }
            ),
            encoding="utf-8",
        )
    assert build_snapshot(tmp_path)["fr"] == {
        "compliance": {"startConfirmation": "ok"},
        "inbound": {"orderStatus": {"ready": "ok"}},
    }
