# WhatsApp Business Cloud API — Activation Guide (Vergeo5)

Goal: official Meta Cloud API for transactional messages (order confirmed / payment received / shipped / delivered / OTP), SMS as fallback. **No WAHA anywhere** — Meta provides a free test number the same day you start, so even development never needs an unofficial gateway.

## What messages cost

Zambia (+260) is in Meta's **Rest of Africa** band. Meta bills per **delivered** message, by the recipient's country. These are Meta's official US dollar list rates from 1 October 2026 ([pricing page](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing)); the published 1 January 2027 file has the same Rest of Africa row.

| Message                                  | Price   |
| ---------------------------------------- | ------- |
| Marketing                                | $0.0225 |
| Utility (order updates)                  | $0.0040 |
| Authentication (sign-in codes)           | $0.0040 |
| Service (chat replies in the 24h window) | $0.0040 |

- The first **1,000 service replies a month** are free for our number.
- Since 1 October 2026, utility templates are charged **even inside an open 24h window**.
- Meta can change the rates on 1 January, 1 April, 1 July and 1 October. When it does, change the `wa_rate_*` values in Admin > Config > Platform (whole millionths of a dollar, so $0.0040 is 4000) and this table. Every change is audited.
- The monthly budget ($60, of which at most $15 marketing) is in the same place. The cost model per order is in `docs/plan/whatsapp-ecosystem.md`, sections 5 and 16.

## Prerequisites (do first)

1. **A phone number NOT registered on any WhatsApp/WhatsApp Business app** — dedicated to the platform. A Zambian mobile (+260 MTN/Airtel/Zamtel) or fixed line works; it must be able to receive an SMS **or voice call** OTP once. After linking, the number cannot be used in the normal WhatsApp apps.
2. **vergeo5.com purchased** (founder action F1) + a business email on it (e.g. hello@vergeo5.com) — makes Business Verification dramatically smoother.
3. **PACRA certificate of incorporation** (+ proof of address: utility bill/bank statement matching the business name) scanned — needed for Business Verification (step 6).
4. A personal Facebook account (any) to bootstrap the Business Portfolio.

## Steps

### 1. Create the Meta Business Portfolio

- Go to **business.facebook.com** → Create a business portfolio.
- Business name: exactly the PACRA-registered name (mismatches stall verification). Add vergeo5.com and the business email; confirm the email link.

### 2. Create the developer app

- **developers.facebook.com** → My Apps → Create App → use case **"Other"** → type **Business** → attach it to the Business Portfolio from step 1.
- In the app dashboard, **Add Product → WhatsApp → Set up**. This auto-creates a **WhatsApp Business Account (WABA)** and gives you:
  - a **TEST phone number** (free, works immediately, can message up to 5 verified recipient numbers),
  - a temporary access token (23h) for first API calls.
- ✅ Development can start TODAY against the test number. Send yourself a hello-world:
  `POST https://graph.facebook.com/v23.0/{phone-number-id}/messages` with `{"messaging_product":"whatsapp","to":"+2609XXXXXXXX","type":"template","template":{"name":"hello_world","language":{"code":"en_US"}}}`.

### 3. Add the real number

- WhatsApp Manager (business.facebook.com/wa/manage) → Phone numbers → **Add phone number** → enter the dedicated +260 number → verify via SMS or voice OTP.
- Set the **display name**: "Convergeo" (customer-facing brand since 10 Dec; must plausibly relate to the business/website; Meta reviews it, usually minutes–48h). The name customers see is the _approved_ display name: check it under WhatsApp Manager → Phone numbers → the number → "Display name status" (must read Approved, not In review). A handle such as "@convergeo" in the chat header is not the display name.
- **Links in messages** are template variables (`{{3}}` track URL), not part of the Meta-approved text. They come from `PUBLIC_SITE_URL`; when it is unset the API uses `https://customer.staging.vergeo5.com` if `ENV=staging`, else `https://vergeo5.com`.

### 4. Permanent access token (production credential)

- Business Settings → Users → **System users** → Add: name `vergeo5-api`, role **Admin**.
- Assign assets to the system user: the **app** (full control) and the **WABA** (full control).
- Generate token → select the app → scopes: `whatsapp_business_messaging` + `whatsapp_business_management` → expiry **never**. Store ONLY in the backend secret store (env var `WHATSAPP_ACCESS_TOKEN`) — never in the repo.

### 5. Webhooks (delivery/read/inbound events)

- App dashboard → WhatsApp → Configuration → Webhook: callback `https://api.vergeo5.com/webhooks/whatsapp`, verify token = random secret (env `WHATSAPP_WEBHOOK_VERIFY_TOKEN`); subscribe to `messages`. The backend must answer the GET challenge, then validate `X-Hub-Signature-256` on POSTs.
- **Also set `WHATSAPP_APP_SECRET`** (App Dashboard → Settings → Basic → **App Secret**; env `WHATSAPP_APP_SECRET`, fallback `META_APP_SECRET`). The POST signature check (`verify_hub_signature`) **fails closed** without it — every delivery-status and inbound STOP/START POST is rejected **403**, silently breaking delivery tracking, SMS-fallback triggers, and opt-out handling, even though the GET challenge still passes. The var is already listed in `infra/.env.example`.

### 6. Business Verification (lifts limits; do in parallel, not blocking dev)

- Business Settings → **Security Centre** → Start Verification: legal name, address, phone, vergeo5.com; upload PACRA certificate + proof of address; verify a business phone/email/domain. Typically days.
- Messaging limits: unverified ≈ **250 business-initiated conversations/day** (plenty for beta) → **1,000/day** on verification → auto-scales (10K → 100K → unlimited) with volume + quality rating. Replies inside the 24h service window are unlimited and free.

### 7. Message templates (create early — approval can take hours–days)

Create in WhatsApp Manager → Message templates, category **Utility** (or Authentication for OTP). v1 set:

- `order_confirmed` — "Your Vergeo5 order {{1}} is confirmed. Total K{{2}}. Track: {{3}}"
- `payment_received` — escrow reassurance copy
- `order_shipped` / `order_ready_pickup` — with tracking/QR link
- `order_delivered` — + review nudge (keep it utility-toned; pure marketing copy → Marketing category and 4× the price)
- `otp_login` (Authentication category, one-tap copy-code button)
- `vendor_new_order` — "New order {{1}} on Vergeo5: {{2}} × {{3}}. Confirm in the vendor app."
- `rfq_job_broadcast` — RFQ provider fan-out; the code sends this **live** on `channel="whatsapp"` (params `{{1}}` category · `{{2}}` service area · `{{3}}` description preview). **Must be submitted to Meta** — otherwise every RFQ broadcast fails with error `132001` and silently downgrades to SMS.

Tickets are delivered in-app via the QR wallet — there is **no** `ticket_delivery` template. The full authoritative registry (`meta_template_name` + variable positions) lives in [`whatsapp-templates.md`](./whatsapp-templates.md).

English first; add Bemba/Nyanja translations as separate template languages later (each language reviewed once).

### 8. Go-live checklist

- App Mode → Live (needs privacy policy URL — legal pages pebble supplies vergeo5.com/privacy).
- Opt-in: collect WhatsApp consent at checkout/signup (checkbox, stored with timestamp) — Meta policy + quality rating both demand it; every template footer offers "Reply STOP".
- Keep quality **green**: transactional sends only to opted-in users. SMS fallback fires on a **synchronous send failure** at dispatch time (`dispatcher.py`). ⚠ A template Graph accepts (HTTP 200) that **later** reports `failed`/`undelivered` via webhook does **not** yet fall back to SMS — the lifecycle-fallback path (`fallback.py::evaluate_lifecycle_fallback`) exists but is not wired to the webhook handler (tracked fix).
- Optional later: **Official Business Account** (green tick) application once brand presence exists.

### Interim before the real number is live

Test number covers all development + internal beta (5 recipients). If public beta starts before display-name/verification clears: SMS-only for order-critical messages. **Never WAHA** — a banned number mid-beta is a trust catastrophe the platform can't afford.

## Order wording swap (order_accepted, out_for_delivery)

The new `order_accepted` and `out_for_delivery` templates replace the wording of the existing `order_confirmed` (vendor accepts) and `order_shipped` (courier pickup) events; no new events. The API sends the old template names until `WHATSAPP_ORDER_TEMPLATES_V2=true` is set, so set it only after Meta shows both new templates (en, bem_ZM, nya_ZM) as Approved. Variables: `order_accepted` {{1}} order ref, {{2}} shop name (`vendor_name`, falls back to "the shop" until the emitter adds it), {{3}} track URL; `out_for_delivery` {{1}} order ref, {{2}} delivery note (`tracking_info`), {{3}} track URL. Template text is in `docs/ops/whatsapp-templates.md`.

## Production send guard (fail closed)

Setting the token and phone number ID does NOT start WhatsApp sends. Two more env values, both closed by default:

- `WHATSAPP_SEND_ENABLED=true`: master kill switch. Unset or anything else means no WhatsApp sends and WhatsApp-first digests go by email.
- `WHATSAPP_PROD_ALLOWLIST`: comma-separated numbers allowed to receive WhatsApp (for example `+260970000001`). Empty or unset means nobody. `*` means everyone (set only at general launch).

A blocked WhatsApp send counts as a permanent failure, so the same message goes by SMS/email as before. Remove `WHATSAPP_SEND_ENABLED` to stop all sends at once; restart the API after changing env.
