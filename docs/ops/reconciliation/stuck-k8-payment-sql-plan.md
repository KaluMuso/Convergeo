# Stuck K8 payment 5730852a (6 Dec) — SQL plan for King (NOT applied)

Read-only findings (prod, 11 Dec):

- `payments.id = 5730852a-9f85-482f-8d82-d8a3833d84ea`, K8.00, MTN, created 6 Dec 10:05 UTC, still `initiated`, never updated.
- Its only order (`13645793-...`) is `cancelled`. It is the only non-terminal payment on prod.
- Lenco answers NOT_FOUND for its reference, so no collection ever existed. The next attempt (Airtel, `64371ba2`, same K8) succeeded and is booked once in the ledger.
- `poll_non_terminal_payments` re-queries it every 30 minutes, hits NOT_FOUND on a stale `initiated` row, and raises the stale-initiated alert each time (about 48 a day). By design it never closes the payment on NOT_FOUND alone.
- The 6 Dec reconciliation report (`local_unmatched` payment 64371ba2 + `provider_unmatched` bceec6da) is a separate issue: the Lenco feed row has no mappable reference. Balances agree. Reports are immutable, so nothing to fix there.

Why closing it is safe: no provider collection, order cancelled, `expired -> success` stays a legal edge if Lenco ever reported a late success.

Run on prod in one transaction (same effect as `transition_payment` + audit row):

```sql
begin;
update public.payments
   set status = 'expired'
 where id = '5730852a-9f85-482f-8d82-d8a3833d84ea'
   and status = 'initiated'
   and amount_ngwee = 800
returning id, status;

do $$ begin
  if not exists (select 1 from public.payments
                  where id = '5730852a-9f85-482f-8d82-d8a3833d84ea' and status = 'expired') then
    raise exception 'payment not expired; aborting';
  end if;
end $$;   -- an exception here aborts the transaction, so the audit row below is never written

insert into public.audit_log (actor, action, entity_type, entity_id, before, after)
values ('00000000-0000-0000-0000-000000000001', 'payment.transition', 'payment',
        '5730852a-9f85-482f-8d82-d8a3833d84ea',
        '{"status":"initiated"}',
        '{"status":"expired","note":"Ops close: Lenco NOT_FOUND since 6 Dec, order cancelled, no collection"}');
commit;
```

Before running, re-check: `select status from payments where id='5730852a-...'` is `initiated`, and no `ledger_transactions` reference it. If the `payments` guard trigger blocks the direct update, stop and tell Claude.
