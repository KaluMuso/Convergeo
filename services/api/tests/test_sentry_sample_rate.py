"""SENTRY_SAMPLE_RATE: default sends all errors; staging can lower it; bad values clamp."""

from __future__ import annotations

from typing import Any

import pytest
from app.core.sentry import init_sentry
from app.settings import Settings

_DSN = "https://public@o0.ingest.invalid/0"


def _init(monkeypatch: pytest.MonkeyPatch, rate: str | None = None) -> dict[str, Any]:
    import sentry_sdk

    captured: dict[str, Any] = {}
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: captured.update(kw))
    monkeypatch.setattr(sentry_sdk, "set_tag", lambda *a, **k: None)
    monkeypatch.delenv("SENTRY_SAMPLE_RATE", raising=False)
    if rate is not None:
        monkeypatch.setenv("SENTRY_SAMPLE_RATE", rate)
    settings = Settings(SENTRY_DSN=_DSN)  # type: ignore[call-arg]
    assert init_sentry(settings) is True
    return captured


def test_default_sample_rate_sends_everything(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = _init(monkeypatch)
    assert captured["sample_rate"] == 1.0
    assert captured["traces_sample_rate"] == 0.0


def test_five_percent_reaches_sdk_init(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = _init(monkeypatch, "0.05")
    assert captured["sample_rate"] == 0.05


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("5", 1.0), ("1.5", 1.0), ("-0.2", 0.0), ("nan", 1.0)],
)
def test_out_of_range_values_are_clamped(
    monkeypatch: pytest.MonkeyPatch, raw: str, expected: float
) -> None:
    captured = _init(monkeypatch, raw)
    assert captured["sample_rate"] == expected
