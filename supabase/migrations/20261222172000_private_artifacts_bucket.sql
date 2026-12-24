-- Private storage bucket `private-artifacts` (post-pilot audit, 18 Dec 2026).
--
-- Account data export (routers/privacy.py, services/privacy/export_purge.py)
-- uploads JSON bundles to `private-artifacts/data-exports/{user_id}/{export_id}.json`
-- and hands the user a 15-minute signed URL. Prod only has kyc-docs, order-evidence
-- and vendor-intake-media, so the export upload would fail there. This creates it.
--
-- Private: public = false, no client-role policies at all. The service role
-- (bypasses RLS) is the only reader/writer; users receive signed URLs only.
--
-- If the bucket already exists (even misconfigured as public), force it private.
--
-- Guarded like 0074_intake_media_bucket.sql: on bare Postgres (CI replay with no
-- storage schema) this is a deliberate no-op. Idempotent.
--
-- Reversible: delete from storage.buckets where id = 'private-artifacts'
-- (after emptying it through the Storage API).

do $$
begin
  if to_regclass('storage.buckets') is null then
    raise notice 'private-artifacts: storage schema absent (bare Postgres) - skipping bucket';
    return;
  end if;

  insert into storage.buckets (id, name, public)
  values ('private-artifacts', 'private-artifacts', false)
  on conflict (id) do update set public = false;
end
$$;
