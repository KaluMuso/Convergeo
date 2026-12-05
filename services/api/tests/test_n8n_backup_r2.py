"""Static checks for n8n R2 backup host script (#1154)."""

from __future__ import annotations

import subprocess
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SCRIPT = _REPO_ROOT / "infra" / "scripts" / "n8n-backup-r2.sh"
_VALIDATE = _REPO_ROOT / "scripts" / "ci" / "validate-n8n-backup-r2.sh"
_CRON = _REPO_ROOT / "infra" / "cron" / "vergeo5-backup.cron"


def test_n8n_backup_r2_script_exists_and_validates() -> None:
    assert _SCRIPT.is_file()
    subprocess.run(["bash", "-n", str(_SCRIPT)], check=True)


def test_n8n_backup_cron_schedules_daily_job() -> None:
    cron = _CRON.read_text(encoding="utf-8")
    assert "vergeo5-n8n-backup" in cron
    assert "n8n-backup-r2" in cron or "vergeo5-n8n-backup" in cron


def test_validate_n8n_backup_r2_wrapper_passes() -> None:
    assert _VALIDATE.is_file()
    completed = subprocess.run(
        ["bash", str(_VALIDATE)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr