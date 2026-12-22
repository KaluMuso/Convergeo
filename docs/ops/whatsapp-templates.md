# WhatsApp Message Templates — Meta Submission Pack (Vergeo5)

Ready for founder action **F5** (Meta Business / WhatsApp Manager). Create each template in **WhatsApp Manager → Message templates**. Category **Utility** unless noted. English (`en`) first; add **Bemba** (`bem_ZM`) and **Nyanja** (`nya_ZM`) as separate language variants on the same template name.

**Rules**

- Transactional copy only (utility tone) — keeps quality rating green and avoids marketing pricing.
- Money placeholders are pre-formatted server-side as `K1,234.56` (integer ngwee → display; no float in code).
- Footer on every template: `Reply STOP to opt out.`
- Variable positions must match the API registry in `services/api/app/services/notifications/templates/whatsapp.py`.

---

## 1. `order_confirmed` (Utility)

**Variables:** `{{1}}` order reference · `{{2}}` total (K-formatted) · `{{3}}` track URL

| Locale     | Body                                                                                       |
| ---------- | ------------------------------------------------------------------------------------------ |
| **en**     | Your Vergeo5 order {{1}} is confirmed. Total {{2}}. Track: {{3}} Reply STOP to opt out.    |
| **bem_ZM** | Order yenu ya Vergeo5 {{1}} yasuminishwa. Total {{2}}. Tebula: {{3}} Lemeni STOP ukuleka.  |
| **nya_ZM** | Order yanu ya Vergeo5 {{1}} yatsimikizidwa. Total {{2}}. Onani: {{3}} Lembani STOP kuleka. |

**Sample values:** `ord-abc123` · `K1,234.56` · `https://vergeo5.com/en/orders/ord-abc123`

---

## 2. `payment_received` (Utility — escrow trust narrative)

**Variables:** `{{1}}` trust narrative line (includes K-formatted amount) · `{{2}}` order reference

| Locale     | Body                                      |
| ---------- | ----------------------------------------- |
| **en**     | {{1}} Order {{2}}. Reply STOP to opt out. |
| **bem_ZM** | {{1}} Order {{2}}. Lemeni STOP ukuleka.   |
| **nya_ZM** | {{1}} Order {{2}}. Lembani STOP kuleka.   |

**i18n slot `trust_narrative` (server fills {{1}} per locale):**

| Locale     | Slot text (amount token = server `formatK`)                 |
| ---------- | ----------------------------------------------------------- |
| **en**     | Your K__ is held safely by Vergeo5 until delivery.          |
| **bem_ZM** | K__ yenu yikwata bwino na Vergeo5 mpaka kufika kwa katundu. |
| **nya_ZM** | K__ yanu ikusungidwa ndi Vergeo5 mpaka kutumiza.            |

**Sample values:** `Your K1,234.56 is held safely by Vergeo5 until delivery.` · `ord-abc123`

---

## 3. `order_shipped` (Utility)

**Variables:** `{{1}}` order reference · `{{2}}` tracking info / link

| Locale     | Body                                                               |
| ---------- | ------------------------------------------------------------------ |
| **en**     | Your Vergeo5 order {{1}} has shipped. {{2}} Reply STOP to opt out. |
| **bem_ZM** | Order yenu {{1}} yatumizwa. {{2}} Lemeni STOP ukuleka.             |
| **nya_ZM** | Order yanu {{1}} yatumizidwa. {{2}} Lembani STOP kuleka.           |

**Sample values:** `ord-abc123` · `Track: https://vergeo5.com/en/orders/ord-abc123`

---

## 4. `order_ready_pickup` (Utility)

**Variables:** `{{1}}` order reference · `{{2}}` pickup details / QR link

| Locale     | Body                                                                       |
| ---------- | -------------------------------------------------------------------------- |
| **en**     | Your Vergeo5 order {{1}} is ready for pickup. {{2}} Reply STOP to opt out. |
| **bem_ZM** | Order yenu {{1}} yikwete kale. {{2}} Lemeni STOP ukuleka.                  |
| **nya_ZM** | Order yanu {{1}} akuyenera kutengedwa. {{2}} Lembani STOP kuleka.          |

**Sample values:** `ord-abc123` · `Collect at Kamwala Trading, stand 12. QR: https://vergeo5.com/en/pickup/ord-abc123`

---

## 5. `order_delivered` (Utility)

**Variables:** `{{1}}` order reference · `{{2}}` review link

| Locale     | Body                                                                                        |
| ---------- | ------------------------------------------------------------------------------------------- |
| **en**     | Your Vergeo5 order {{1}} was delivered. Share your experience: {{2}} Reply STOP to opt out. |
| **bem_ZM** | Order yenu {{1}} yafika. Lemeni ifiwayo: {{2}} Lemeni STOP ukuleka.                         |
| **nya_ZM** | Order yanu {{1}} adafika. Lembani ndemanga: {{2}} Lembani STOP kuleka.                      |

**Sample values:** `ord-abc123` · `https://vergeo5.com/en/orders/ord-abc123/review`

---

## 6. `vendor_new_order` (Utility)

**Variables:** `{{1}}` order reference · `{{2}}` product title · `{{3}}` quantity

| Locale     | Body                                                                        |
| ---------- | --------------------------------------------------------------------------- |
| **en**     | New order {{1}} on Vergeo5: {{2}} × {{3}}. Confirm in the vendor app.       |
| **bem_ZM** | Order yambi {{1}} pa Vergeo5: {{2}} × {{3}}. Tukishisheni mu vendor app.    |
| **nya_ZM** | Order yatsopano {{1}} pa Vergeo5: {{2}} × {{3}}. Tsimikizani mu vendor app. |

**Sample values:** `ord-abc123` · `Samsung A15 128GB` · `2`

---

## 7. `otp_login` (Authentication)

**Variables:** `{{1}}` OTP code · **Copy-code button** (index 0) uses the same code.

| Locale     | Body                                                                                |
| ---------- | ----------------------------------------------------------------------------------- |
| **en**     | Your Vergeo5 login code is {{1}}. It expires in 10 minutes. Do not share this code. |
| **bem_ZM** | Code yenu ya kulowa mu Vergeo5 ni {{1}}. Ilekefwa mu miniti 10. Musosele code iyi.  |
| **nya_ZM** | Code yanu yolowera mu Vergeo5 ndi {{1}}. Imatha mu mphindi 10. Musagawane code iyi. |

**Button:** Authentication → **Copy code** (OTP auto-fill).

**Sample values:** `482913`

---

## 8. `rfq_job_broadcast` (Utility — RFQ provider fan-out)

**Variables:** `{{1}}` service category · `{{2}}` service area · `{{3}}` description preview

> **Live send — must be submitted.** The API sends this on `channel="whatsapp"` when an RFQ is broadcast to matching providers (`services/api/app/services/rfq/broadcast.py`). If it is **not** approved by Meta, every RFQ broadcast fails `132001` and silently downgrades to SMS.

| Locale     | Body                                                                                                   |
| ---------- | ------------------------------------------------------------------------------------------------------ |
| **en**     | New Vergeo5 quote request in {{1}} ({{2}}): {{3}} Open the vendor app to quote. Reply STOP to opt out. |
| **bem_ZM** | _(add translation — F5 language variant; keep vernacular human-reviewed per D27)_                      |
| **nya_ZM** | _(add translation — F5 language variant; keep vernacular human-reviewed per D27)_                      |

**Sample values:** `Plumbing` · `Lusaka — Kabulonga` · `Fix a burst geyser pipe, urgent`

---

## 9. `rfq_opened` (Utility — vendor RFQ inbox; proposed / Meta approval pending)

**Variables:** none

> No customer message text or contact detail is sent to WhatsApp. The provider opens
> the authenticated vendor app to read the request. Submit this exact static body to
> Meta under founder gate F5 before activating RFQ-thread WhatsApp delivery.

| Locale     | Body                                                                                              |
| ---------- | ------------------------------------------------------------------------------------------------- |
| **en**     | A customer opened a Vergeo5 quote request. Open the vendor app to respond. Reply STOP to opt out. |
| **bem_ZM** | _(add translation — F5 language variant; keep vernacular human-reviewed per D27)_                 |
| **nya_ZM** | _(add translation — F5 language variant; keep vernacular human-reviewed per D27)_                 |

---

## 10. `rfq_reply` (Utility — RFQ conversation update; proposed / Meta approval pending)

**Variables:** none

> The same template serves either party and contains no free-text message body. The
> dispatcher addresses only the counterparty recorded by the authenticated RFQ route.
> Submit this exact static body to Meta under founder gate F5 before activation.

| Locale     | Body                                                                                  |
| ---------- | ------------------------------------------------------------------------------------- |
| **en**     | You have a new reply to a Vergeo5 quote request. Open the app. Reply STOP to opt out. |
| **bem_ZM** | _(add translation — F5 language variant; keep vernacular human-reviewed per D27)_     |
| **nya_ZM** | _(add translation — F5 language variant; keep vernacular human-reviewed per D27)_     |

---

## 11. `rfq_quoted` (Utility — customer quote update; proposed / Meta approval pending)

**Variables:** `{{1}}` quoted price (K-formatted)

> Submit this exact body and one-variable ordering to Meta under founder gate F5
> before activation. No thread id, message text, or customer/vendor contact is sent.

| Locale     | Body                                                                                                |
| ---------- | --------------------------------------------------------------------------------------------------- |
| **en**     | Your Vergeo5 quote request has a quote for {{1}}. Open the app to review it. Reply STOP to opt out. |
| **bem_ZM** | _(add translation — F5 language variant; keep vernacular human-reviewed per D27)_                   |
| **nya_ZM** | _(add translation — F5 language variant; keep vernacular human-reviewed per D27)_                   |

**Sample values:** `K2,500.00`

---

## 12. `event_cancelled` (Utility — ticket holders)

**Variables:** `{{1}}` event title · `{{2}}` event date/time · `{{3}}` refund detail line

> **Live send — must be submitted.** The API enqueues this when an organiser cancels a paid
> event (`services/api/app/services/events/cancellation.py`). Without Meta approval, sends fail
> `132001` and downgrade to SMS.

| Locale     | Body                                                                              |
| ---------- | --------------------------------------------------------------------------------- |
| **en**     | Vergeo5 update: {{1}} on {{2}} was cancelled. {{3}} Reply STOP to opt out.        |
| **bem_ZM** | _(add translation — F5 language variant; keep vernacular human-reviewed per D27)_ |
| **nya_ZM** | _(add translation — F5 language variant; keep vernacular human-reviewed per D27)_ |

**Sample values:** `Jazz Night` · `15 Aug 2026, 18:00 UTC` · `Your payment refund is being processed by Vergeo5.`

---

## 13. `event_schedule_changed` (Utility — ticket holders)

**Variables:** `{{1}}` event title · `{{2}}` new date/time · `{{3}}` venue / location

| Locale     | Body                                                                                                  |
| ---------- | ----------------------------------------------------------------------------------------------------- |
| **en**     | Vergeo5 update: {{1}} is now on {{2}} at {{3}}. Check the app for your ticket. Reply STOP to opt out. |
| **bem_ZM** | _(add translation — F5 language variant)_                                                             |
| **nya_ZM** | _(add translation — F5 language variant)_                                                             |

**Sample values:** `Jazz Night` · `20 Aug 2026, 18:00 UTC` · `Lusaka Showgrounds`

---

## 14. `ops_uptime_alert` (Utility — founder paging)

**Variables:** `{{1}}` monitor name · `{{2}}` alert details · `{{3}}` alert timestamp (UTC)

> Used by n8n `uptime-alert.json` — calls WhatsApp Cloud API **directly** (not the notification
> outbox) so API outages still page the founder.

| Locale | Body                                                                                       |
| ------ | ------------------------------------------------------------------------------------------ |
| **en** | Vergeo5 ops alert: {{1}} — {{2}} at {{3}}. Check UptimeRobot / n8n. Reply STOP to opt out. |

**Sample values:** `API /health` · `Monitor is DOWN` · `2026-07-21T14:30:00Z`

---

## API wiring (reference)

- Env: `WHATSAPP_TOKEN` (or `WHATSAPP_ACCESS_TOKEN`), `WHATSAPP_PHONE_NUMBER_ID`, optional `WHATSAPP_API_VERSION` (default `v23.0`).
- Endpoint: `POST https://graph.facebook.com/{version}/{phone-number-id}/messages`
- Payload built by `WhatsAppAdapter` + `build_cloud_api_template()` — see `services/api/tests/test_whatsapp_adapter.py`.

## Test-number E2E (post F5)

1. Add your personal +260 number as a test recipient in WhatsApp Manager.
2. Set env vars on staging API.
3. Enqueue an outbox row with `channel=whatsapp`, `template=order_confirmed`, and a fixture payload (see tests).
4. Trigger internal dispatch cron — expect `message_status=sent` webhook (M14-P03).

---

## `payout_sent` (Utility, vendor-facing; 4 variables since the K150 payout policy)

**Variables:** `{{1}}` gross payout · `{{2}}` Lenco transfer fee · `{{3}}` net sent · `{{4}}` destination label. All money is K-formatted server-side from integer ngwee; the fee is `K0.00` when Vergeo5 absorbs it.

| Locale | Body                                                                    |
| ------ | ----------------------------------------------------------------------- |
| **en** | Convergeo payout: {{1}} minus transfer fee {{2}} = {{3}} sent to {{4}}. |

**Footer:** `Reply STOP to opt out`

**Sample values:** `K150.00` · `K8.50` · `K141.50` · `MTN number ending 1234`

## OTP over WhatsApp (send-SMS hook)

The `send-sms-otp` edge function sends the sign-in code through the `otp_login` authentication
template (copy-code button) on the official Cloud API. **No SMS** (King, 21 Dec 2026: Africa's
Talking/MTN SMS parked until paying customers). Email sign-in and Google stay as the fallback
methods in the app. WAHA is never used for codes (D35).

- Select with `SMS_OTP_TRANSPORT=whatsapp`. Default `disabled`. Also needs
  `SMS_OTP_WHATSAPP_ENABLED=true`, the master switch `WHATSAPP_SEND_ENABLED=true`, a matching
  `WHATSAPP_PROD_ALLOWLIST` entry (or `*`), `WHATSAPP_TOKEN` (or `WHATSAPP_ACCESS_TOKEN`) and
  `WHATSAPP_PHONE_NUMBER_ID` as Supabase function secrets. No AT credentials are needed.
- Optional: `WHATSAPP_OTP_TEMPLATE` (default `otp_login`), `WHATSAPP_OTP_LANGUAGE` (default `en`),
  `WHATSAPP_API_VERSION` (default v23.0).
- The code goes to the pending `new_phone` when present, otherwise `phone`.
- Any miss (switched off, not on the allowlist, rate limit, Meta error, timeout) returns a plain
  message telling the person to use email or Google; never retried, so a timeout cannot send two
  codes. Best-effort limit of 3 codes per number per 10 minutes per function instance; Supabase
  Auth's own SMS limits stay authoritative.
- Database limit (migration `20261221220000_whatsapp_otp_send_limit.sql`): at most 3 codes per number
  per 10 minutes and a global cap per 24 hours (`WHATSAPP_OTP_DAILY_CAP`, default 200), shared by
  every function instance. Only an HMAC of the number is stored. If the database cannot answer, no
  code is sent (fail closed). The database check (1.5 s) and the Meta call share a 4 s budget, under
  Auth's 5 s hook limit; if less than 0.5 s is left, Meta is not called. Needs `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`, which Supabase
  provides to edge functions. The hook payload carries no client IP, so there is no per-IP limit
  here; Supabase Auth's own per-IP limits apply before the hook runs.
- `WHATSAPP_PROD_ALLOWLIST=*` does not open sign-in codes by itself. Everyone is allowed only when
  `WHATSAPP_OTP_ALLOW_ALL=true` is also set as a function secret. Only +260 mobile numbers
  (`+260[79]xxxxxxxx`) are accepted. Non-allowlisted and switched-off cases return the same message.
- Set Supabase Auth, Phone provider, SMS OTP expiry to 600 seconds (dashboard setting, not in config.toml).
- Error contract: Supabase Auth only passes a hook's message to the app when the hook answers
  HTTP 200 (or 202) with `Content-Type: application/json` and `{"error":{"http_code","message"}}`;
  any other status makes Auth drop the body and return a generic 500. So every WhatsApp failure is
  sent as HTTP 200 with that error object (`http_code` 400, 429 or 503 is what the app sees).
  The phone sign-in form still shows its own generic send-failed text instead of that message
  (UI, for Cursor: show `error.message`, or make the generic copy point to email or Google).
- A Cloud API 200 means accepted, not delivered. A number that is not on WhatsApp fails later
  (error 131026) on the status webhook; the person then uses email or Google.
- Staging finding (21 Dec 2026, King): `otp_login` (Authentication, `en`, Meta template ID
  1582837463878079, already approved; do not recreate) reached the test phone only after that phone
  had sent "Hi" to the business number first. Three earlier sends with no prior chat were accepted
  by Meta but never delivered. Meta's docs do not describe this. Portfolio limits (250 unique
  recipients per 24h until verified) are not the cause at this volume. Until the Meta error code is
  visible (unmatched-status logging), treat first-contact delivery as unproven and keep email and
  Google as the visible fallback.
- Codes and tokens are never logged; only the last four digits of the number.

### `otp_login` template (Authentication, create in WhatsApp Manager)

Category **Authentication**, name `otp_login`, language **English** (`en`). Meta writes the body
itself; you only choose options:

| Setting | Value |
| --- | --- |
| Body | Fixed by Meta: `{{1}} is your verification code.` (code only, no other text allowed) |
| Add security recommendation | **On** (adds "For your security, do not share this code.") |
| Add expiry time | **On, 10 minutes** (footer "This code expires in 10 minutes.") |
| Button | **Copy code**, label `Copy code` |
| Validity period | 10 minutes (so a late delivery is dropped, not shown) |

**Before the staging test:** set Supabase Auth, Phone provider, *SMS OTP expiry* to **600 seconds** on staging and prod. The template says the code expires in 10 minutes, so Auth must agree or the code dies earlier than the message says.

The API call sends the code as the body parameter and again as the button parameter, which is what
the copy-code button needs. Create `bem_ZM` and `nya_ZM` versions after native review of the
button label only; the body text is Meta's.


---

## Phase 1 program additions (19 Dec 2026): three templates still to submit

The program's seven utility templates map onto the registry like this. Four are already in the registry and in this pack; **three are new and must be submitted to Meta** (category Utility, `en` first, then `bem_ZM` / `nya_ZM`). Customer-facing copy says **Convergeo**; the shop domain is vergeo5.com. Footer on all: `Reply STOP to opt out`.

| Program name       | Registry / Meta name    | Status                                                                                                                                                                                                                                                                                   |
| ------------------ | ----------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `order_placed`     | `order_confirmed` (#1)  | Template exists, submit as is. **Event wiring is missing:** `events.py` maps `order_placed` only to the vendor (`vendor_new_order`); `order_confirmed` is the later vendor-accepts event. Code follow-up: add a customer notification at order placement, separate from `order_accepted` |
| `order_accepted`   | `order_accepted`        | **NEW, below.** Replaces the wording of `order_confirmed` (same event: vendor confirms). Code follow-up                                                                                                                                                                                  |
| `out_for_delivery` | `out_for_delivery`      | **NEW, below.** Replaces the wording of `order_shipped` at courier pickup. Code follow-up                                                                                                                                                                                                |
| `delivered`        | `order_delivered` (#5)  | Exists                                                                                                                                                                                                                                                                                   |
| `refund_sent`      | `refund_sent`           | **NEW, below.** Code in PR #1679 (flag `whatsapp_refund_sent`)                                                                                                                                                                                                                           |
| `vendor_new_order` | `vendor_new_order` (#6) | Exists                                                                                                                                                                                                                                                                                   |
| `payout_sent`      | `payout_sent`           | Exists (4 variables)                                                                                                                                                                                                                                                                     |

### `order_accepted` (Utility, customer)

**Variables:** `{{1}}` order reference · `{{2}}` shop name · `{{3}}` track URL

| Locale     | Body                                                                                   |
| ---------- | -------------------------------------------------------------------------------------- |
| **en**     | Good news: {{2}} accepted your Convergeo order {{1}} and is preparing it. Track: {{3}} |
| **bem_ZM** | Mukwai: {{2}} yasuminisha order yenu {{1}} aya Convergeo. Tebula: {{3}}                |
| **nya_ZM** | Zabwino: {{2}} yavomereza order yanu {{1}} ya Convergeo. Onani: {{3}}                  |

Samples: `ord-abc123` · `Vergeo Gadgets` · `https://vergeo5.com/en/orders/ord-abc123`

### `out_for_delivery` (Utility, customer)

**Variables:** `{{1}}` order reference · `{{2}}` delivery note (courier/rider name and phone, or pickup point) · `{{3}}` track URL

| Locale     | Body                                                         |
| ---------- | ------------------------------------------------------------ |
| **en**     | Your Convergeo order {{1}} is on its way. {{2}} Track: {{3}} |
| **bem_ZM** | Order yenu {{1}} ili mu nshila. {{2}} Tebula: {{3}}          |
| **nya_ZM** | Order yanu {{1}} ili panjira. {{2}} Onani: {{3}}             |

Samples: `ord-abc123` · `Rider: Mwansa 0971 000 000.` · `https://vergeo5.com/en/orders/ord-abc123`

### `refund_sent` (Utility, customer)

**Variables:** `{{1}}` refund amount (K-formatted) · `{{2}}` order reference · `{{3}}` destination label (e.g. `MTN number ending 1234`)

Refunds go only to the Mobile Money number that paid (ledger-orchestrated payout, no refunds API).

| Locale     | Body                                                         |
| ---------- | ------------------------------------------------------------ |
| **en**     | Your refund of {{1}} for order {{2}} has been sent to {{3}}. |
| **bem_ZM** | Refund yenu ya {{1}} ya order {{2}} yatumwa kuli {{3}}.      |
| **nya_ZM** | Refund yanu ya {{1}} ya order {{2}} yatumizidwa ku {{3}}.    |

Samples: `K250.00` · `ord-abc123` · `MTN number ending 1234`

Bemba and Nyanja wording above is a draft: have a native speaker review before submitting (see `packages/i18n/messages/PHASE1_NATIVE_REVIEW.md`).

**Code follow-up:** each new name needs a `WhatsAppTemplateDefinition` in `services/api/app/services/notifications/templates/whatsapp.py`, SMS and email bodies, and an event wired through the outbox. Flags default OFF.
