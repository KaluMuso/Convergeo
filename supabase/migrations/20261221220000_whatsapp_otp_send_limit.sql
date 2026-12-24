-- WhatsApp sign-in code send limit (King, 21 Dec 2026; hardening F1 for PR #1698).
-- The send-sms-otp edge function keeps an in-memory limiter per function instance; that is not
-- enough once the allowlist opens. This adds a database-backed limit shared by every instance:
--   * per number: at most p_per_number codes in the last p_window_seconds
--   * global: at most p_daily_cap codes in the last 24 hours (cost and abuse ceiling)
-- Only a salted hash of the number is stored, never the number. Server-side only (service_role).
--
-- Rollback:
--   drop function if exists public.whatsapp_otp_try_acquire(text, integer, integer, integer);
--   drop table if exists public.whatsapp_otp_attempts;

create table if not exists public.whatsapp_otp_attempts (
  id bigint generated always as identity primary key,
  phone_hash text not null,
  attempted_at timestamptz not null default now()
);

create index if not exists whatsapp_otp_attempts_hash_time_idx
  on public.whatsapp_otp_attempts (phone_hash, attempted_at desc);
create index if not exists whatsapp_otp_attempts_time_idx
  on public.whatsapp_otp_attempts (attempted_at desc);

alter table public.whatsapp_otp_attempts enable row level security;
revoke all on public.whatsapp_otp_attempts from public, anon, authenticated;

create or replace function public.whatsapp_otp_try_acquire(
  p_phone_hash text,
  p_per_number integer,
  p_window_seconds integer,
  p_daily_cap integer
) returns text
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_recent integer;
  v_day integer;
begin
  if p_phone_hash is null or length(p_phone_hash) < 16
     or p_per_number < 1 or p_window_seconds < 1 or p_daily_cap < 1 then
    return 'invalid';
  end if;

  -- One writer per number at a time, so count-then-insert cannot be raced.
  perform pg_advisory_xact_lock(hashtextextended(p_phone_hash, 0));

  select count(*) into v_recent
    from public.whatsapp_otp_attempts
   where phone_hash = p_phone_hash
     and attempted_at > now() - make_interval(secs => p_window_seconds);
  if v_recent >= p_per_number then
    return 'number_limit';
  end if;

  select count(*) into v_day
    from public.whatsapp_otp_attempts
   where attempted_at > now() - interval '24 hours';
  if v_day >= p_daily_cap then
    return 'daily_cap';
  end if;

  insert into public.whatsapp_otp_attempts (phone_hash) values (p_phone_hash);
  delete from public.whatsapp_otp_attempts where attempted_at < now() - interval '2 days';
  return 'ok';
end;
$$;

revoke all on function public.whatsapp_otp_try_acquire(text, integer, integer, integer)
  from public, anon, authenticated;
grant execute on function public.whatsapp_otp_try_acquire(text, integer, integer, integer)
  to service_role;
