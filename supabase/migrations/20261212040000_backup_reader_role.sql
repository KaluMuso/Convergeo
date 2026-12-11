-- Read-only database login for the independent nightly backup (OCI VM -> Backblaze B2).
--
-- The Hetzner backup reuses the service-role connection string. The independent backup must not:
-- it gets its own role that can read every table (pg_read_all_data) and nothing else.
--   * LOGIN but NO password here. King sets the password by hand after the push:
--       alter role backup_reader password '<generated>';      -- SQL editor, never committed
--   * default_transaction_read_only = on, so even a mistaken statement cannot write.
--   * CONNECTION LIMIT 2 (one dump + one count query).
--   * statement_timeout 30 min, idle_in_transaction_session_timeout 10 min.
--   * BYPASSRLS: pg_dump runs with row_security off and refuses to run against RLS tables otherwise.
--     That is read-only access to rows, the same visibility the service role has today.
--   * No CREATE, no schema ownership, no EXECUTE beyond PUBLIC defaults.
--
-- Additive only; no table, function or policy is touched. Idempotent (safe to re-run).
--
-- Down (manual, documented because role drops are not run by the migration tool):
--   reassign owned by backup_reader to postgres;   -- nothing is owned, this is a no-op safety
--   drop owned by backup_reader;
--   drop role if exists backup_reader;

do $backup_reader$
begin
  if not exists (select 1 from pg_roles where rolname = 'backup_reader') then
    create role backup_reader login nosuperuser nocreatedb nocreaterole noinherit noreplication bypassrls connection limit 2;
  end if;
end
$backup_reader$;

alter role backup_reader with login nosuperuser nocreatedb nocreaterole noreplication bypassrls connection limit 2;
alter role backup_reader set default_transaction_read_only = on;
alter role backup_reader set statement_timeout = '30min';
alter role backup_reader set idle_in_transaction_session_timeout = '10min';

grant pg_read_all_data to backup_reader;
grant connect on database postgres to backup_reader;
