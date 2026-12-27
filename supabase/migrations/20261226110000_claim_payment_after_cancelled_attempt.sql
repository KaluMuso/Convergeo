-- Pay-later: let a buyer pay again after an unanswered Mobile Money attempt was closed.
--
-- The API closes an unanswered attempt as `cancelled` only after Lenco confirmed nothing was
-- collected, and keeps the order `placed` ("Awaiting payment"). claim_payable_payment used to
-- refuse any new attempt while another attempt on the checkout was not `failed`, so a
-- cancelled attempt blocked "Pay now" for good. With `pay_later` on, a `cancelled` attempt no
-- longer blocks.
-- Everything else is unchanged: a success, a live attempt (initiated/ussd_pushed/pay_offline),
-- an expired attempt (still reconcilable) or a failed attempt without a terminal provider
-- verdict still blocks, and an exception row from a late collection of the closed prompt
-- still returns `collection_exception` (money is resolved first, by the refund path).
--
-- The whole pay-later behaviour sits behind the `pay_later` flag, created OFF here. While it is
-- off or missing this function refuses exactly as before: every other attempt that is not a
-- confirmed failure blocks, including a cancelled one.
--
-- Reversible: delete from public.feature_flags where flag = 'pay_later'; and re-apply the definition from 20260929120000_service_payment_obligations_and_claims.sql.

insert into public.feature_flags (flag, enabled, description) values
  ('pay_later', false,
   'Pay later: an unpaid Mobile Money or card order stays open for a short window so the buyer can try the payment again. Default OFF.')
on conflict (flag) do nothing;

create or replace function public.claim_payable_payment(
 p_checkout_id uuid, p_actor_id uuid, p_payment_id uuid, p_rail text,
 p_reference text, p_raw jsonb, p_resume boolean default false
) returns jsonb language plpgsql security definer set search_path = '' as $$
declare
 c public.checkout_groups%rowtype; o record; attempt public.payments%rowtype;
 obligation public.service_payment_obligations%rowtype;
 v_pay_later boolean := exists(
   select 1 from public.feature_flags where flag='pay_later' and enabled);
begin
 perform public.lock_payment_checkout_scope(p_checkout_id);
 select * into c from public.checkout_groups where id=p_checkout_id for update;
 if not found or c.customer_id is distinct from p_actor_id then
   return jsonb_build_object('result','not_owned');
 end if;
 if c.status <> 'pending' or c.total_ngwee <= 0 or p_rail not in ('mtn','airtel','card') then
   return jsonb_build_object('result','not_payable');
 end if;
 select * into obligation from public.service_payment_obligations where checkout_group_id=c.id;
 if obligation.id is not null and not public.service_obligation_is_valid(obligation.id) then
   return jsonb_build_object('result','invalid_obligation');
 end if;
 if not exists(select 1 from public.orders where checkout_group_id=c.id or id=obligation.order_id) then
   return jsonb_build_object('result','order_required');
 end if;
 -- Match cancellation/settlement lock ordering: checkout -> payments -> orders.
 perform 1 from public.payments where checkout_group_id=c.id order by id for update;
 for o in select * from public.orders
   where checkout_group_id=c.id or id=obligation.order_id order by id for update
 loop
   if o.customer_id <> p_actor_id or o.cod or o.status <> 'placed' then
     return jsonb_build_object('result','order_not_payable');
   end if;
 end loop;
 if obligation.id is not null then
   perform pg_advisory_xact_lock(hashtext('order_escrow:'||obligation.order_id::text));
   if exists(select 1 from public.order_money_gates where order_id=obligation.order_id)
      or exists(select 1 from public.refunds where order_id=obligation.order_id
                and status in ('pending','processing','awaiting_payout','needs_destination','manual_review','completed'))
      or exists(select 1 from public.disputes where order_id=obligation.order_id
                and status in ('open','vendor_responded','under_review')) then
     return jsonb_build_object('result','service_funds_held');
   end if;
 end if;
 if obligation.id is not null and (
   obligation.amount_ngwee <> c.total_ngwee or
   (obligation.leg='balance' and (obligation.work_acknowledged_at is null
     or not public.service_buyer_acknowledged(obligation.job_id)))
 ) then return jsonb_build_object('result','obligation_not_payable'); end if;
 if exists(select 1 from public.payments p where p.checkout_group_id=c.id and (
     p.status='success' or
     (p.id<>p_payment_id and not (v_pay_later and p.status='cancelled')
       and (p.status<>'failed'
            or coalesce(p.raw->>'terminal_provider_failure','false')<>'true'))
 )) then return jsonb_build_object('result','unresolved_attempt'); end if;
 if exists(select 1 from public.payment_collection_exceptions e join public.payments p on p.id=e.payment_id
           where p.checkout_group_id=c.id) then
   return jsonb_build_object('result','collection_exception');
 end if;
 if p_resume then
   select * into attempt from public.payments where id=p_payment_id;
   if not found or attempt.checkout_group_id<>c.id or attempt.rail<>'card'
      or attempt.lenco_reference<>p_reference or attempt.status not in ('initiated','ussd_pushed','pay_offline') then
     return jsonb_build_object('result','not_resumable');
   end if;
 else
   insert into public.payments(id,checkout_group_id,provider,rail,lenco_reference,amount_ngwee,status,raw)
   values(p_payment_id,c.id,'lenco',p_rail,p_reference,c.total_ngwee,'initiated',coalesce(p_raw,'{}'));
 end if;
 return jsonb_build_object('result','claimed','payment_id',p_payment_id,
                          'amount_ngwee',c.total_ngwee,'obligation_id',obligation.id);
end; $$;
revoke all on function public.claim_payable_payment(uuid,uuid,uuid,text,text,jsonb,boolean)
 from public,anon,authenticated;
grant execute on function public.claim_payable_payment(uuid,uuid,uuid,text,text,jsonb,boolean) to service_role;
