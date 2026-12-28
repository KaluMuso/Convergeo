"""Private buckets: the migrations, run against a stand-in for Supabase storage (#1648).

Plain Postgres has no ``storage`` schema, so the bucket migrations skip there and nothing
else in CI shows what they do. Each test builds the few storage objects they need inside a
transaction, runs the real migration files, and rolls back.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest
from app.main import create_app
from app.routers import privacy
from app.services.privacy import export_purge
from tests.rls.conftest import MIGRATIONS_DIR, PERSONA_UIDS, REPO_ROOT, Persona, PgConn, SqlResult

BUCKET_MIGRATIONS = sorted(
    path
    for path in MIGRATIONS_DIR.glob("*.sql")
    if re.search(r"storage\.(buckets|objects)", path.read_text())
)
STORAGE = """
CREATE SCHEMA IF NOT EXISTS storage;
CREATE TABLE IF NOT EXISTS storage.buckets (id text PRIMARY KEY, name text, public boolean);
CREATE TABLE IF NOT EXISTS storage.objects (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), bucket_id text, name text);
ALTER TABLE storage.objects ENABLE ROW LEVEL SECURITY;
CREATE OR REPLACE FUNCTION storage.foldername(name text) RETURNS text[] LANGUAGE sql IMMUTABLE
  AS $$ SELECT (string_to_array(name, '/'))[1:array_length(string_to_array(name, '/'), 1) - 1] $$;
GRANT USAGE ON SCHEMA storage TO anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON storage.objects TO anon, authenticated;
"""


def _after_migrations(db: PgConn, check: str, *, before: str = "") -> SqlResult:
    migrations = "\n".join(path.read_text() for path in BUCKET_MIGRATIONS)
    result = db.run_script(f"BEGIN;\n{STORAGE}\n{before}\n{migrations}\n{check}\nROLLBACK;\n")
    assert result.ok, result.error
    return result


def test_the_export_bucket_is_private_even_if_it_was_public(db: PgConn) -> None:
    result = _after_migrations(
        db,
        "SELECT 'public=' || public FROM storage.buckets WHERE id = 'private-artifacts';",
        before="INSERT INTO storage.buckets (id, name, public) VALUES "
        "('private-artifacts', 'private-artifacts', true) "
        "ON CONFLICT (id) DO UPDATE SET public = true;",
    )
    assert "public=false" in result.rows


def test_every_bucket_the_migrations_create_is_private(db: PgConn) -> None:
    result = _after_migrations(
        db, "SELECT 'bucket=' || id || ':' || public FROM storage.buckets ORDER BY id;"
    )
    buckets = [row for row in result.rows if row.startswith("bucket=")]
    assert "bucket=private-artifacts:false" in buckets
    assert all(row.endswith(":false") for row in buckets)


@pytest.mark.parametrize("persona", [Persona.ANON, Persona.CUSTOMER, Persona.VENDOR, Persona.ADMIN])
def test_no_browser_role_can_touch_an_export(db: PgConn, persona: Persona) -> None:
    """Not even the person it belongs to: the file is reached only through a signed link."""
    uid = PERSONA_UIDS[persona]
    role = "anon" if uid is None else "authenticated"
    owner = PERSONA_UIDS[Persona.CUSTOMER]
    claims = json.dumps({"role": role, **({"sub": uid} if uid else {})})
    result = _after_migrations(
        db,
        f"""
INSERT INTO storage.objects (bucket_id, name)
  VALUES ('private-artifacts', 'data-exports/{owner}/export.json');
SELECT set_config('request.jwt.claims', '{claims}', true);
SET LOCAL ROLE {role};
SELECT 'seen=' || count(*) FROM storage.objects WHERE bucket_id = 'private-artifacts';
WITH changed AS (UPDATE storage.objects SET name = name || 'x'
    WHERE bucket_id = 'private-artifacts' RETURNING 1)
  SELECT 'changed=' || count(*) FROM changed;
WITH gone AS (DELETE FROM storage.objects WHERE bucket_id = 'private-artifacts' RETURNING 1)
  SELECT 'deleted=' || count(*) FROM gone;
DO $$ BEGIN
  INSERT INTO storage.objects (bucket_id, name) 
    VALUES ('private-artifacts', 'data-exports/{uid}/mine.json');
  RAISE EXCEPTION 'browser role wrote to the export bucket';
EXCEPTION WHEN insufficient_privilege THEN NULL;
END $$;
""",
    )
    assert "seen=0" in result.rows
    assert "changed=0" in result.rows
    assert "deleted=0" in result.rows


def test_exports_are_short_lived_and_the_daily_job_is_wired(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DATA_EXPORT_TTL_HOURS", raising=False)
    assert privacy.SIGNED_URL_TTL_SECONDS <= 15 * 60
    assert export_purge.export_ttl_hours() == 24
    # The sweep looks where the export is written.
    assert privacy.PRIVATE_EXPORT_BUCKET == export_purge.PRIVATE_EXPORT_BUCKET
    assert privacy.EXPORT_PATH_PREFIX == export_purge.EXPORT_PATH_PREFIX

    workflow = json.loads((REPO_ROOT / "infra" / "n8n" / "export-purge.json").read_text())
    nodes = {node["name"]: node for node in workflow["nodes"]}
    trigger = next(n for n in nodes.values() if n["type"] == "n8n-nodes-base.scheduleTrigger")
    assert trigger["parameters"]["rule"]["interval"] == [
        {"field": "days", "daysInterval": 1, "triggerAtHour": 6}
    ]
    assert workflow["settings"]["timezone"] == "Africa/Lusaka"  # 06:00 there is 04:00 UTC
    following = [step["node"] for step in workflow["connections"][trigger["name"]]["main"][0]]
    call = next(nodes[name]["parameters"] for name in following)
    path = "/internal/privacy/export-purge-tick"
    assert (call["method"], call["url"].endswith(path)) == ("POST", True)
    assert "post" in create_app().openapi()["paths"][path]


def test_the_sweep_removes_old_exports_from_the_bucket() -> None:
    """Folder by folder, as the export writes them: ``data-exports/<user>/<export>.json``."""
    folders = {
        "data-exports": [{"name": "u1"}, {"name": "u2"}],
        "data-exports/u1": [
            {"name": "old.json", "created_at": "2026-12-20T10:00:00Z"},
            {"name": "new.json", "created_at": "2026-12-25T09:00:00Z"},
        ],
        "data-exports/u2": [{"name": "old.json", "created_at": "2026-12-23T10:00:00Z"}],
    }
    bucket = MagicMock()
    bucket.list.side_effect = lambda path: folders[path]
    service = MagicMock()
    service.client.storage.from_.return_value = bucket
    result = export_purge.run_export_purge(
        service, now=datetime(2026, 12, 25, 12, tzinfo=UTC), ttl_hours=24
    )
    service.client.storage.from_.assert_called_with("private-artifacts")
    bucket.remove.assert_called_once_with(["data-exports/u1/old.json", "data-exports/u2/old.json"])
    assert (result.scanned, result.deleted) == (3, 2)
