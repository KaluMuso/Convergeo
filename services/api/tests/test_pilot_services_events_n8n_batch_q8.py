"""Static safety contract for Batch Q8 pilot services/events n8n ticks."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, cast

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_N8N_DIR = _REPO_ROOT / "infra" / "n8n"
_ACTIVATION_DOC = _REPO_ROOT / "docs" / "ops" / "n8n-pilot-services-events-activation.md"

_BATCH_Q8_FILES: tuple[tuple[str, str, str], ...] = (
    ("event-release.json", "/internal/event-release/tick", "INTERNAL_EVENT_RELEASE_TOKEN"),
    (
        "event-refund-jobs.json",
        "/internal/event-refund-jobs/tick",
        "INTERNAL_EVENT_REFUND_JOBS_TOKEN",
    ),
    ("rfq-job-expiry.json", "/internal/jobs/expire-tick", "INTERNAL_JOB_JOBS_TOKEN"),
    (
        "service-auto-confirm.json",
        "/internal/job-completion/auto-confirm",
        "INTERNAL_JOB_COMPLETION_TOKEN",
    ),
)

_SECRET_PATTERNS = (
    re.compile(r"dev-internal-event-release"),
    re.compile(r"dev-internal-event-refund-jobs"),
    re.compile(r"dev-internal-job-jobs"),
    re.compile(r"dev-internal-job-completion"),
    re.compile(r"Bearer "),
    re.compile(r"service_role"),
)


def _load(name: str) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads((_N8N_DIR / name).read_text(encoding="utf-8")))


def _http_node(workflow: dict[str, Any]) -> dict[str, Any]:
    for node in workflow["nodes"]:
        if node["type"] == "n8n-nodes-base.httpRequest":
            return cast(dict[str, Any], node)
    raise AssertionError("missing httpRequest node")


@pytest.mark.parametrize("filename,endpoint,token_env", _BATCH_Q8_FILES)
def test_batch_q8_workflow_ships_inactive_with_money_alert_binding(
    filename: str, endpoint: str, token_env: str
) -> None:
    workflow = _load(filename)
    http = _http_node(workflow)
    params = cast(dict[str, Any], http["parameters"])
    raw = (_N8N_DIR / filename).read_text(encoding="utf-8")

    assert workflow["active"] is False
    assert workflow["settings"]["errorWorkflow"] == "REPLACE_WITH_MONEY_ERROR_WORKFLOW_ID"
    assert workflow["settings"].get("executionTimeout", 0) >= 180
    if filename == "event-refund-jobs.json":
        assert http["retryOnFail"] is False
    else:
        assert http["retryOnFail"] is True
        assert http["maxTries"] == 3
        assert http["waitBetweenTries"] == 5000
    assert params["method"] == "POST"
    assert params["url"] == "={{$env.API_URL}}" + endpoint
    headers = params["headerParameters"]["parameters"]
    assert headers == [{"name": "X-Internal-Token", "value": "={{$env." + token_env + "}}"}]
    response_opts = params["options"]["response"]["response"]
    assert response_opts["fullResponse"] is True
    assert "Dry Run Enabled?" in {n["name"] for n in workflow["nodes"]}
    own_switch = filename == "service-auto-confirm.json"
    assert ("N8N_SERVICE_AUTO_CONFIRM_DRY_RUN" in raw) is own_switch
    assert ("N8N_PILOT_TICKS_DRY_RUN" in raw) is not own_switch
    assert "money-workflow-error-alert" in workflow["meta"]["description"]
    for pattern in _SECRET_PATTERNS:
        assert not pattern.search(raw)
    assert '"active": true' not in raw


def test_activation_checklist_exists_and_stays_unchecked() -> None:
    text = _ACTIVATION_DOC.read_text(encoding="utf-8")
    for filename, _, _ in _BATCH_Q8_FILES:
        assert filename in text
    assert "money-workflow-error-alert.json" in text
    assert "N8N_PILOT_TICKS_DRY_RUN" in text
    assert "N8N_SERVICE_AUTO_CONFIRM_DRY_RUN" in text
    assert "Keep `service-auto-confirm.json` off in the pilot" in text
    assert "- [ ]" in text
    assert "Do not import" in text or "do not import" in text
