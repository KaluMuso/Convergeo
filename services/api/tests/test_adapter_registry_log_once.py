"""Unconfigured-adapter errors are logged once per process, not on every dispatch tick."""

from __future__ import annotations

import logging

import pytest
from app.services.notifications import adapter_registry
from app.services.notifications.adapter_registry import UnconfiguredAdapter, build_adapters


def test_unconfigured_email_logged_once_across_ticks(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    for env in ("AT_API_KEY", "AT_USERNAME", "AT_SENDER_ID", "RESEND_API_KEY", "ENV"):
        monkeypatch.delenv(env, raising=False)
    monkeypatch.setattr(adapter_registry, "_logged_unconfigured", set())

    with caplog.at_level(logging.WARNING, logger=adapter_registry.logger.name):
        for _ in range(5):
            adapters = build_adapters()

    # Still fails closed and retryable on every tick.
    assert isinstance(adapters["email"], UnconfiguredAdapter)
    assert adapters["email"].retryable is True
    email_logs = [r for r in caplog.records if "Email adapter not configured" in r.message]
    sms_logs = [r for r in caplog.records if "SMS adapter not configured" in r.message]
    assert len(email_logs) == 1
    assert email_logs[0].levelno == logging.ERROR
    assert len(sms_logs) == 1
