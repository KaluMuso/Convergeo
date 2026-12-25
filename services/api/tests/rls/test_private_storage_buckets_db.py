"""Private buckets: the migrations, run against a stand-in for Supabase storage (#1648).

Plain Postgres has no ``storage`` schema, so the bucket migrations skip there and nothing
else in CI shows what they do. Each test builds the few storage objects they need inside a
transaction, runs the real migration files, and rolls back.
"""

from __future__ import annotations

import json

import pytest
from app.routers import privacy
from app.services.privacy import export_purge
from tests.rls.conftest import MIGRATIONS_DIR, PERSONA_UIDS, REPO_ROOT, Persona, PgConn, SqlResult

BUCKET_MIGRATIONS = sorted(
    path for path in MIGRATIONS_DIR.glob("*.sql") if "storage.buckets" in path.read_text()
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
        before="INSERT INTO storage.buckets VALUES "
        "('private-artifacts', 'private-artifacts', true);",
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
WITH gone AS (DELETE FROM storage.objects WHERE bucket_id = 'private-artifacts' RETURNING 1)
  SELECT 'deleted=' || count(*) FROM gone;
SAVEPOINT s;
DO $$ BEGIN
  INSERT INTO storage.objects (bucket_id, name) VALUES ('private-artifacts', 'data-exports/x');
  RAISE EXCEPTION 'browser role wrote to the export bucket';
EXCEPTION WHEN insufficient_privilege THEN NULL;
END $$;
""",
    )
    assert "seen=0" in result.rows
    assert "deleted=0" in result.rows


def test_exports_are_short_lived_and_removed_every_day(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATA_EXPORT_TTL_HOURS", raising=False)
    assert privacy.SIGNED_URL_TTL_SECONDS <= 15 * 60
    assert export_purge.export_ttl_hours() == 24
    # The sweep looks where the export is written.
    assert privacy.PRIVATE_EXPORT_BUCKET == export_purge.PRIVATE_EXPORT_BUCKET
    assert privacy.EXPORT_PATH_PREFIX == export_purge.EXPORT_PATH_PREFIX

    workflow = json.loads((REPO_ROOT / "infra" / "n8n" / "export-purge.json").read_text())
    nodes = {node["type"]: node["parameters"] for node in workflow["nodes"]}
    interval = nodes["n8n-nodes-base.scheduleTrigger"]["rule"]["interval"]
    assert interval == [{"field": "days", "daysInterval": 1, "triggerAtHour": 4}]
    assert nodes["n8n-nodes-base.httpRequest"]["url"].endswith(
        "/internal/privacy/export-purge-tick"
    )
