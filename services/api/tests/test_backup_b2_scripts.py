"""Postgres-free, network-free tests for the independent B2 backup scripts.

The scripts run on the OCI VM; here psql, pg_dump, gpg, docker and aws are small stubs on PATH so
the real control flow (counts, two recipients, size check, uploads, heartbeat) is exercised.
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parents[3]
_BACKUP = _REPO / "infra" / "scripts" / "db-backup-b2.sh"
_RESTORE = _REPO / "infra" / "scripts" / "db-restore-test-b2.sh"
_CRON = _REPO / "infra" / "cron" / "oci-backup.cron"
_MIGRATION = _REPO / "supabase" / "migrations" / "20261222175000_backup_reader_role.sql"

_STUBS = {
    "psql": r"""#!/usr/bin/env bash
case "$*" in
  *"to_char"*"public.orders"*) echo "2026-12-11T10:00:00Z";;
  *"count(*)"*) echo "${STUB_COUNT:-42}";;
esac
""",
    "pg_dump": r"""#!/usr/bin/env bash
[ "${STUB_DUMP_FAIL:-0}" = 1 ] && exit 3
head -c "${STUB_DUMP_BYTES:-80000}" /dev/zero | tr '\0' 'x'
""",
    # gpg --import / --list-keys succeed; --encrypt copies stdin to the -o file and
    # records the recipients.
    "gpg": r"""#!/usr/bin/env bash
out=""; rec=()
while [ $# -gt 0 ]; do
  case "$1" in -o) out="$2"; shift;; -r) rec+=("$2"); shift;; esac; shift
done
if [[ " $* " == *" --decrypt "* ]]; then cp "${@: -1}" "$out"; exit 0; fi
if [ -n "$out" ]; then cat > "$out"; echo "${rec[*]}" > "$STUB_DIR/recipients"; fi
exit 0
""",
    "docker": r"""#!/usr/bin/env bash
case "$*" in
  *pg_restore*) exit 0;;
  *"relrowsecurity"*) echo "${STUB_NORLS:-}";;
  *"max(created_at)"*) echo "${STUB_NEWEST-2026-12-11T10:00:00Z}";;
  *"count(*)"*) echo "${STUB_RESTORED_COUNT:-42}";;
  *"exec -i"*) cat > /dev/null; exit 0;;
esac
exit 0
""",
    "aws": r"""#!/usr/bin/env bash
args=("$@")
for i in "${!args[@]}"; do [ "${args[$i]}" = "--endpoint-url" ] && unset 'args[i]' 'args[i+1]'; done
set -- "${args[@]}"
echo "$*" >> "$STUB_DIR/aws.log"
if [ "$1 $2" = "s3 cp" ] && [[ "$3" == s3://* ]]; then
  src="${3#s3://*/}"; [ -f "$STUB_DIR/bucket/$src" ] || exit 1; cp "$STUB_DIR/bucket/$src" "$4"
elif [ "$1 $2" = "s3 cp" ]; then
  dst="${4#s3://*/}"; mkdir -p "$STUB_DIR/bucket/$(dirname "$dst")"; cp "$3" "$STUB_DIR/bucket/$dst"
elif [ "$1 $2" = "s3api list-objects-v2" ]; then
  for i in "$@"; do [ "$prev" = "--prefix" ] && key="$i"; prev="$i"; done
  f="$STUB_DIR/bucket/$key"; [ -f "$f" ] && stat -c %s "$f" || echo None
fi
""",
}


@pytest.fixture()
def env(tmp_path: Path) -> dict[str, str]:
    stub = tmp_path / "bin"
    stub.mkdir()
    for name, body in _STUBS.items():
        p = stub / name
        p.write_text(body)
        p.chmod(p.stat().st_mode | stat.S_IEXEC)
    (tmp_path / "b2.env").write_text(
        "B2_KEY_ID=kid\nB2_APP_KEY=SECRETVALUE123\nB2_ENDPOINT=https://s3.us-west-004.backblazeb2.com\nB2_BUCKET=bkt\n"
    )
    (tmp_path / "reader.env").write_text("BACKUP_READER_URL=postgresql://u:PGPASSWORD99@h/db\n")
    (tmp_path / "a.asc").write_text("x")
    return {
        **os.environ,
        "PATH": f"{stub}:{os.environ['PATH']}",
        "STUB_DIR": str(tmp_path),
        "BACKUP_B2_ENV_FILE": str(tmp_path / "b2.env"),
        "BACKUP_READER_ENV_FILE": str(tmp_path / "reader.env"),
        "BACKUP_PUBLIC_KEY": str(tmp_path / "a.asc"),
        "BACKUP_RESTORE_PUBLIC_KEY": str(tmp_path / "a.asc"),
        "BACKUP_GPG_FPR": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
        "BACKUP_RESTORE_FPR": "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB",
        "BACKUP_LOCAL_DIR": str(tmp_path / "local"),
        "BACKUP_GNUPGHOME": str(tmp_path / "gnupg"),
    }


def _run(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["bash", str(_BACKUP), *args], env=env, capture_output=True, text=True)


def test_scripts_parse() -> None:
    for s in (_BACKUP, _RESTORE):
        subprocess.run(["bash", "-n", str(s)], check=True)


def test_nightly_encrypts_to_both_keys_uploads_and_writes_heartbeat(env: dict[str, str]) -> None:
    r = _run(env)
    assert r.returncode == 0, r.stderr
    tmp = Path(env["STUB_DIR"])
    assert (tmp / "recipients").read_text().split() == [
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
        "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB",
    ]
    bucket = tmp / "bucket"
    dumps = list((bucket / "db" / "daily").glob("*.dump.gpg"))
    assert len(dumps) == 1
    assert (bucket / "db" / "daily" / (dumps[0].name + ".sha256")).exists()
    hb = json.loads((bucket / "heartbeat" / "latest.json").read_text())
    assert hb["name"] == dumps[0].name
    assert hb["recipients"] == [
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
        "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB",
    ]
    assert hb["counts"]["orders"] == 42 and set(hb["counts"]) >= {
        "payments",
        "ledger_postings",
        "payouts",
    }
    assert hb["bytes"] == dumps[0].stat().st_size
    # No secret ever reaches output.
    assert "SECRETVALUE123" not in r.stdout + r.stderr
    assert "PGPASSWORD99" not in r.stdout + r.stderr


def test_manual_goes_to_manual_prefix_and_leaves_nightly_heartbeat_alone(
    env: dict[str, str],
) -> None:
    r = _run(env, "manual")
    assert r.returncode == 0, r.stderr
    bucket = Path(env["STUB_DIR"]) / "bucket"
    assert list((bucket / "db" / "manual").glob("*.dump.gpg"))
    assert not (bucket / "heartbeat" / "latest.json").exists()


def test_failed_pg_dump_fails_job_and_uploads_nothing(env: dict[str, str]) -> None:
    r = _run({**env, "STUB_DUMP_FAIL": "1"})
    assert r.returncode != 0
    assert not (Path(env["STUB_DIR"]) / "bucket").exists()
    assert not list(Path(env["BACKUP_LOCAL_DIR"]).glob("*.gpg"))


def test_tiny_dump_is_rejected_and_not_uploaded(env: dict[str, str]) -> None:
    r = _run({**env, "STUB_DUMP_BYTES": "100"})
    assert r.returncode == 1
    assert "too small" in r.stderr
    assert not (Path(env["STUB_DIR"]) / "bucket").exists()


def test_non_numeric_count_fails_before_dump(env: dict[str, str]) -> None:
    r = _run({**env, "STUB_COUNT": "oops"})
    assert r.returncode == 1


def test_missing_second_recipient_is_a_config_error(env: dict[str, str]) -> None:
    e = dict(env)
    del e["BACKUP_RESTORE_FPR"]
    assert _run(e).returncode == 2


def test_missing_b2_setting_is_a_config_error(env: dict[str, str]) -> None:
    Path(env["BACKUP_B2_ENV_FILE"]).write_text("B2_KEY_ID=kid\n")
    assert _run(env).returncode == 2


def _restore(env: dict[str, str], **extra: str) -> subprocess.CompletedProcess[str]:
    tmp = Path(env["STUB_DIR"])
    repo = tmp / "repo"
    for f in (
        "scripts/ops/restore-smoke.sql",
        "scripts/ops/recovery-rls-check.sql",
        "scripts/db/ledger-invariants.sql",
    ):
        (repo / f).parent.mkdir(parents=True, exist_ok=True)
        (repo / f).write_text("select 1;")
    e = {
        **env,
        "REPO_DIR": str(repo),
        "RESULT_FILE": str(tmp / "result.json"),
        "TMPDIR": str(tmp),
        **extra,
    }
    return subprocess.run(["bash", str(_RESTORE)], env=e, capture_output=True, text=True)


def _backup_then_restore(
    env: dict[str, str], **extra: str
) -> tuple[subprocess.CompletedProcess[str], dict[str, Any]]:
    assert _run(env).returncode == 0
    (Path(env["STUB_DIR"]) / "read.env").write_text(Path(env["BACKUP_B2_ENV_FILE"]).read_text())
    r = _restore(
        {**env, "BACKUP_B2_READ_ENV_FILE": str(Path(env["STUB_DIR"]) / "read.env")}, **extra
    )
    return r, json.loads((Path(env["STUB_DIR"]) / "result.json").read_text())


def test_restore_test_passes_on_good_restore_and_writes_marker(env: dict[str, str]) -> None:
    r, res = _backup_then_restore(env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert res["status"] == "pass"
    assert (Path(env["STUB_DIR"]) / "bucket" / "heartbeat" / "restore-test.json").exists()


def test_restore_test_fails_when_row_counts_drift_beyond_tolerance(env: dict[str, str]) -> None:
    r, res = _backup_then_restore(env, STUB_RESTORED_COUNT="10")
    assert r.returncode == 1
    assert res["status"] == "fail" and "row count" in res["detail"]


def test_restore_test_fails_when_a_public_table_has_rls_off(env: dict[str, str]) -> None:
    r, res = _backup_then_restore(env, STUB_NORLS="vendor_notes")
    assert r.returncode == 1
    assert "RLS off on: vendor_notes" in res["detail"]


def test_restore_test_fails_on_checksum_mismatch(env: dict[str, str]) -> None:
    assert _run(env).returncode == 0
    bucket = Path(env["STUB_DIR"]) / "bucket" / "db" / "daily"
    dump = next(bucket.glob("*.dump.gpg"))
    dump.write_bytes(dump.read_bytes() + b"tamper")
    (Path(env["STUB_DIR"]) / "read.env").write_text(Path(env["BACKUP_B2_ENV_FILE"]).read_text())
    r = _restore({**env, "BACKUP_B2_READ_ENV_FILE": str(Path(env["STUB_DIR"]) / "read.env")})
    assert r.returncode == 1
    assert "checksum" in json.loads((Path(env["STUB_DIR"]) / "result.json").read_text())["detail"]


def test_restore_test_fails_when_a_small_table_restores_empty(env: dict[str, str]) -> None:
    r, res = _backup_then_restore({**env, "STUB_COUNT": "3"}, STUB_RESTORED_COUNT="0")
    assert r.returncode == 1 and "row count" in res["detail"]


def test_restore_test_fails_when_nightly_dump_is_old(env: dict[str, str]) -> None:
    assert _run(env).returncode == 0
    hb = Path(env["STUB_DIR"]) / "bucket" / "heartbeat" / "latest.json"
    data = json.loads(hb.read_text())
    data["finished_utc"] = "2026-01-01T00:00:00Z"
    hb.write_text(json.dumps(data))
    (Path(env["STUB_DIR"]) / "read.env").write_text(Path(env["BACKUP_B2_ENV_FILE"]).read_text())
    r = _restore({**env, "BACKUP_B2_READ_ENV_FILE": str(Path(env["STUB_DIR"]) / "read.env")})
    assert r.returncode == 1
    assert (
        "nightly job stopped"
        in json.loads((Path(env["STUB_DIR"]) / "result.json").read_text())["detail"]
    )


def test_restore_test_fails_when_restored_orders_is_empty(env: dict[str, str]) -> None:
    r, res = _backup_then_restore(env, STUB_NEWEST="")
    assert r.returncode == 1 and "no orders" in res["detail"]


def test_fingerprint_must_be_40_hex(env: dict[str, str]) -> None:
    assert _run({**env, "BACKUP_GPG_FPR": "KINGFPR"}).returncode == 2


def test_vault_schema_is_not_dumped_and_region_is_derived() -> None:
    body = _BACKUP.read_text()
    assert "--exclude-schema=vault" in body
    assert "backblazeb2" in body and "B2_REGION" in body


def test_backup_never_uses_service_role_or_read_calls() -> None:
    body = _BACKUP.read_text()
    assert "SUPABASE_DB_URL" not in body and "service_role" not in body
    # write-only key: no head-object / get-object / delete on the bucket
    for banned in ("head-object", "get-object", "s3 rm", "delete-object", "s3 sync"):
        assert banned not in body
    assert "set -x" not in body


def test_restore_test_asserts_everything_the_plan_promises() -> None:
    body = _RESTORE.read_text()
    for needle in (
        "restore-smoke.sql",
        "recovery-rls-check.sql",
        "ledger-invariants.sql",
        "relrowsecurity",
        "sha256sum",
        "TOLERANCE_PCT",
        "docker rm -f",
        "heartbeat/restore-test.json",
        "--no-owner",
    ):
        assert needle in body, needle
    assert "set -x" not in body


def test_cron_runs_on_oci_offset_from_hetzner() -> None:
    cron = _CRON.read_text()
    assert "CRON_TZ=Africa/Lusaka" in cron
    assert "vergeo5-db-backup-b2" in cron and "vergeo5-db-restore-test-b2" in cron
    # Hetzner jobs: 02:00/14:00, 03:15, Sunday 03:30. The OCI nightly must not share a minute.
    assert "\n45 3 * * *" in cron


def test_backup_reader_migration_is_read_only_and_has_no_password() -> None:
    sql = _MIGRATION.read_text().lower()
    assert "grant pg_read_all_data to backup_reader" in sql
    assert "default_transaction_read_only = on" in sql
    assert "connection limit 2" in sql
    stripped = "\n".join(x for x in sql.splitlines() if not x.lstrip().startswith("--"))
    assert "noinherit" not in stripped  # NOINHERIT would make pg_read_all_data useless on PG16+
    assert "nosuperuser" in sql and "nocreaterole" in sql
    # A non-superuser (Supabase postgres) may not name the attribute in ALTER ROLE.
    alters = [x for x in sql.splitlines() if x.startswith("alter role")]
    assert alters and not any("superuser" in x for x in alters)
    code = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    assert "password" not in code
    for banned in (
        "service_role",
        "grant all",
        "grant insert",
        "grant update",
        "grant delete",
        "createdb\n",
    ):
        assert banned not in code
    name = _MIGRATION.name.lower()
    assert not any(w in name for w in ("auth", "api", "key", "token", "secret"))
