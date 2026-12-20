# WhatsApp ecosystem — design (20 Dec 2026, design only, no code)

Status: DRAFT for review (Codex review required before any code). Owner: King. Scope: WhatsApp **Cloud API only**. WAHA is not used for any of this (the D35 intake lane is retired by this program, see section 7; D35 Amendment A, Channel posting, is untouched and out of scope).

Builds on, and where noted supersedes: `docs/ops/whatsapp-phase2-design.md` (19 Dec), `docs/ops/notification-compliance.md`, `docs/ops/whatsapp-cloud-api-setup.md`, `docs/ops/whatsapp-templates.md`.

Supersedes in phase2-design: the cost table (utility inside an open window is no longer free from 1 Oct 2026, section 5). Everything else in phase2-design (alert subscriptions, three Flows, $15 marketing cap, quiet hours 20:00-07:00) is kept and folded into Phases B and C.

## 1. Goals and non-goals

Goals

- One Convergeo WhatsApp number becomes a working front door for four personas: unknown, customer, verified vendor, admin.
- Every state change goes through the **same guarded functions and audit log** the web/vendor/admin apps use. WhatsApp is a new client, never a new write path.
- Fewest messages possible per task (Flows and buttons over multi-step chat), because Meta now bills almost every message (section 5).
- Fail closed and flag-gated at every layer, default OFF, King flips flags.

Non-goals

- No payout-method changes, no KYC, no bank/MoMo number entry, no password or OTP entry over chat. Ever.
- No free-text AI agent that acts. Ask Vergeo (RAG) may _answer_ product questions for the unknown persona behind its existing quotas; it never executes actions.
- No groups, no customer-to-customer threads (D37 holds). No WAHA.
- No new push of marketing without explicit opt-in.

## 2. Architecture

```
Meta Cloud API ──webhook──▶ POST /webhooks/whatsapp         (exists: HMAC verified, STOP/START)
                              │  verify signature, dedupe on wamid, drop if message age > 10 min for actions
                              ▼
                  services/whatsapp/engine  (NEW, owned by API)
                    1 identity resolver  (phone → persona)
                    2 session + state    (wa_sessions: persona, menu node, pending confirm, expiry)
                    3 menu registry      (per persona, declarative, button/list limits enforced)
                    4 action handlers    ──▶ existing services (orders, returns, payouts-read, listings, rfq, tickets)
                    5 audit              (wa_events + the existing audit_log written by guarded functions)
                    6 reply composer     ──▶ notification_outbox (session replies and templates)

Meta Flows  ──encrypted──▶ POST /webhooks/whatsapp/flows   (NEW data-exchange endpoint, Meta encryption)
                              └▶ same engine handlers; flow_token bound to profile + flow + expiry

n8n (schedules only) ──internal token──▶ /internal/whatsapp/*  (enqueue weekly summaries, digests, nudges)
```

Rules of the road

- **The API owns the conversation.** Inbound parsing, identity, menus, actions, replies and audit all live in `services/api`. n8n never writes to the DB, never reads chat content, never replies to a chat. n8n only triggers scheduled jobs by calling internal, token-guarded endpoints (same pattern as `internal_digest.py`); the API decides recipients, consent, quiet hours and sends via the outbox.
- **All outbound goes through `notification_outbox`.** Template sends (out of window) and session replies (in window) are both outbox rows, so consent, dedupe, quiet hours, the marketing cap, staging allowlist and `whatsapp_guard` (`WHATSAPP_SEND_ENABLED`, `WHATSAPP_PROD_ALLOWLIST`) apply uniformly. Session replies get a new `kind=session` that is only valid while the 24h window is open, and are never retried after it closes.
- **Guarded functions only.** Handlers call the existing state-machine functions (order accept/decline/ready, returns lane functions, listing price/stock updates, RFQ responses). No raw status UPDATEs from the engine (convention 4). If a needed guarded function does not exist, it is added to the owning service first, with its own tests.
- **Idempotency.** Every inbound `wamid` and every Flow submission has an idempotency key stored in `wa_events` (unique). Meta retries and double taps produce one action.
- **Money in integer ngwee**, formatted with the shared `formatK` equivalent server-side (convention 1). WhatsApp text never carries a float.
- **i18n.** Message bodies from `packages/i18n` notification keys, no hardcoded strings in handlers. English first; Bemba/Nyanja after native review.

### 2.1 Identity (verified sender phone → persona)

The sender's phone (`messages[].from`, E.164) is matched in this order. First match wins, but a phone can hold several roles, so the session records the active persona and each privileged action re-checks its own role.

| Order | Persona  | Rule (all must hold)                                                                                                                                                                                                                                                                   |
| ----- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1     | admin    | phone in `admin_whatsapp_allowlist` (admin-managed table, admin-app only) AND linked profile has admin role AND flag `wa_persona_admin` on                                                                                                                                             |
| 2     | vendor   | active row in a **new dedicated `wa_vendor_bindings`** table (modelled on `intake_vendor_bindings`, migration 0073: unique active msisdn, explicit admin enrolment, revocation timestamp) for that sender, AND `vendors.status='active'`, `kyc_tier >= 1`, flag `wa_persona_vendor` on |
| 3     | customer | `profiles.phone` = sender AND phone verified (phone OTP) AND flag `wa_persona_customer` on                                                                                                                                                                                             |
| 4     | unknown  | anything else; also the fallback when a flag is off                                                                                                                                                                                                                                    |

- A phone that is both vendor and customer gets a one-time "Shopping or my shop?" choice, remembered in the session, switchable from the menu footer.
- A phone number is a weak credential (SIM swap, recycled numbers). Mitigations: `vendors.whatsapp_msisdn` is an owner-editable storefront contact number (`patch_vendor_profile`) and is **never** used for identity; vendors are bound only by an admin-enrolled `wa_vendor_bindings` row (unique active phone, enrolled by admin after KYC with a one-time code proving the vendor controls the number, revoked on vendor suspension, number change or admin action, which also kills sessions); customers can re-link from the app ("Link WhatsApp", code sent from their phone) and links older than 90 days require re-confirmation before any state-changing action; any action beyond read-only gets a confirm step (section 4); a number change on a profile or vendor invalidates sessions immediately and emails the account.
- Unknown senders can never read account data. Order tracking for unknown senders is by order reference **plus** the phone on the order, or a signed link, never by reference alone.

### 2.2 Sessions and state

`wa_sessions(phone_hash, persona, node, pending_action jsonb, confirm_token_hash, expires_at, last_inbound_at)`. Sessions expire at 24h (the service window) or 30 minutes idle for pending confirms. Phone stored encrypted; logs carry masked numbers only (`mask_recipient`). Window-open state is derived from `last_inbound_at`.

### 2.3 WhatsApp Flows

- Flows are Meta-hosted forms. Definitions are JSON in the repo (`infra/whatsapp/flows/*.json`), versioned, published to Meta by a documented script, never edited in Meta's UI only.
- Data endpoint `POST /webhooks/whatsapp/flows` implements Meta's encryption: RSA-OAEP (SHA-256) wrapped AES-128-GCM request, response encrypted with the flipped IV, plus the `ping` health action. Private key in env (`WHATSAPP_FLOWS_PRIVATE_KEY`), never in the repo; key rotation documented.
- `flow_token` = HMAC-signed `{profile_or_vendor_id, flow, nonce, exp}`, 15 min lifetime, single use on submit. The endpoint re-resolves identity from the token and refuses if the persona flag is off.
- Per-field server validation (Pydantic strict), per-phone rate limit, no PII in logs, idempotent submit.
- A Flow can be launched from an open-window interactive message (priced as a service message) or from a utility template with a Flow button when out of window (priced as that utility message). **Flows have no extra fee.**
- Latency budget: Flow screens answer < 1.5s p95; the endpoint must not call slow third parties inline.

### 2.4 Flags (all default OFF, fail closed, admin-write, audited in `config_audit`)

`whatsapp_engine` (master) · `wa_persona_customer|vendor|admin|unknown` · `wa_flow_<name>` per Flow · `wa_marketing` (separate from everything) · existing env switches `WHATSAPP_SEND_ENABLED` / `WHATSAPP_PROD_ALLOWLIST` remain the outermost kill switch, so nothing reaches real users until King widens the allowlist.

## 3. Menus per persona

WhatsApp limits shape the menus: reply buttons max 3 (20-char titles), list messages max 10 rows, Flows for anything with more than two inputs. Every menu node has "0 Main menu" and "Talk to a person". Every node that mutates data shows a confirm step.

### 3.1 Unknown (public)

Entry greeting: one interactive list, no account data.

1. **Shop**: deep link to the customer app/category, or "Ask Vergeo" product Q&A (existing RAG, guest quota 3/day, no actions).
2. **Track an order**: asks for order reference; answers only if the phone matches the order's phone, else sends a sign-in/track link.
3. **Sell on Convergeo**: vendor interest Flow (business name, what you sell, town, visit slot) → creates a lead row and a visit request (lead portal). No KYC, prices or payout data in the Flow.
4. **Talk to a person**: creates a support ticket and notifies support (email + admin board); reply in the 24h window by a human from the admin inbox. Out of hours: "We will reply on <next opening>" via the same window.

### 3.2 Customer (verified phone)

Main list: My orders · Confirm cash on delivery · Returns · Support tickets · Bookings (events/services) · My preferences · Shop · Talk to a person.

- **My orders**: last 5 with status; tap one for status, ETA and the track link. Read only.
- **COD confirm**: for COD orders awaiting customer acknowledgment (COD ≤ K500, verified phone required): buttons "Confirm" / "Cancel order". This is a **new guarded customer-acknowledgment operation** with its own persisted state and expiry. It is NOT `confirm_cod_collection` (which records cash collected, posts ledger entries, releases funds, and is vendor/admin only) and does not use the vendor/admin order CONFIRM transition. Prerequisite for A6; if King prefers, drop this item from Phase A.
- **Returns**: Return Flow (pick delivered order within window → item → reason → optional photo → confirm). Creates a return through `services/returns`; money follows the existing refund path (refund only to the paying Mobile Money number; card refunds park).
- **Tickets**: list open tickets, resend a ticket QR/link, start a ticket transfer link (existing ticket_transfer service, link opens the app; no ticket ownership change inside chat).
- **Bookings**: list upcoming service/event bookings; reschedule/cancel opens the app link unless the vendor's policy allows a one-tap cancel (then confirm step).
- **Preferences**: language, WhatsApp on/off, per-kind alert toggles (back in stock, price drop, review request). "Stop all" = STOP semantics.

### 3.3 Vendor (verified)

Main list: Orders · Price and stock · Add product · My balance · Questions and RFQs · Weekly summary · Talk to a person.

- **Orders** (the high-frequency path): a `vendor_new_order` template carries buttons **Accept / Decline / Details**. Accept and Decline call the existing order functions. After accept, one session message with **Ready for pickup / Dispatched** button. Decline asks reason via a 3-button choice. Windows of 24h accept + 12h reminder (King, 6 Dec) are unchanged, enforced by the guarded function, not by chat.
- **Price and stock Flow**: pick product (search or recent list) → new price and/or stock for variants → confirm screen with old/new values. Writes through the vendor listing update function. Large price changes trigger the confirm and email rule (section 4).
- **Add product Flow**: name, category, unit/specs, price, stock, up to 3 photos (≤ 8 later in the app) → creates a **draft** listing / proposed catalog product (same pending-approval path as the web proposer; invisible and unbuyable until approved). This replaces the WAHA intake lane (section 7).
- **My balance**: read only: released balance, held in escrow, last payout date and status. Shows the payout-method _status_ ("MTN ending 9005") but never changes it; a "Change payout number" row sends a secure app link (authenticated session in the vendor app), nothing more.
- **Questions and RFQs**: list open customer questions (listing-anchored enquiries) and RFQs with a "Reply" Flow (short text or quote amount in ngwee-validated numeric field). Replies are vendor-authored; AI may suggest in-app but never auto-sends.
- **Weekly summary**: utility template pushed by schedule (orders, earnings released, low stock). Opt-out per vendor; falls back to email.

### 3.4 Admin (allowlisted, step-up)

Main list: Today's digest · Approvals · Alerts · Reconciliation status · Talk to a person.

- **Digest**: the existing `/internal/digest` numbers (GMV, orders by status, payouts due count, KYC queue depth) as one message. Read only.
- **Approvals**: pending **catalog products** and **vendor-proposed listings** with Approve / Reject / Open in admin. Anything involving KYC, payouts, refunds, commissions or flags is "Open in admin" only (link to the Cloudflare-Access protected admin app). Approve/Reject needs a confirm tap plus an admin step-up (one-time 6-digit code sent to the admin's email, valid 5 min) because a hijacked admin SIM must not approve anything alone.
- **Alerts**: ops alerts (payment sweeper, reconciliation red, outbox backlog, quality rating drop) pushed as utility messages, one per incident with a cooldown; "Ack" button writes an acknowledgement row.

## 4. Hard rules

1. **Payout changes and KYC never via WhatsApp.** No handler may read or write payout method, MoMo/bank numbers, KYC documents or status transitions. A CI test greps the handler registry for forbidden service imports. Requests for these produce a short refusal plus a secure app link (authenticated, short-lived, one-time).
2. **Confirm step for every state change.** The engine shows what will change (old → new, amount in K) with Confirm / Cancel buttons; the confirm token is single use, bound to phone and action hash, 10 min lifetime. Read-only paths need none.
3. **Big price changes**: a change of more than 20% or more than K200 (both in `platform_config`) requires the confirm step **and** sends an email alert to the vendor's account email plus an ops board row; a change of more than 50%, or outside the catalog price band, is refused in chat with an app link. Price and stock updates are rate-limited per vendor (e.g. 30/hour).
4. **Consent.** Utility messages about an order/booking the person created need the recorded WhatsApp opt-in (`whatsapp_opt_in_at`); marketing kinds need explicit per-kind opt-in with source and timestamp, never inferred from a purchase. STOP turns off all WhatsApp for the profile; START restores only the snapshot of what was opted in before STOP (new work: today's handler sets every channel on, which this program must replace). Marketing fails closed (missing/malformed preference or failed lookup = no send).
5. **Quiet hours** for marketing 20:00-07:00 Lusaka (queued, not dropped, per King 19 Dec). Transactional is never deferred. Admin and vendor operational alerts are transactional.
6. **Marketing cap**: $15/month, kill switch in `platform_config`, enforced from a spend ledger (section 5.4). Marketing never falls back to SMS; to email only if the person opted into email. Frequency: max 1 per person per day, 3 per week. If Meta quality rating goes yellow or red, all marketing pauses automatically and ops is alerted.
7. **Privacy.** No customer phone numbers shown to vendors and no vendor personal numbers to customers beyond what existing order flows already expose. Logs mask numbers. Message content retention short (default 30 days for `wa_events` payload, 1 year for action audit rows), included in data export and deletion (Zambia DPA).
8. **Rate limits and abuse.** Per-phone limit (e.g. 30 inbound/minute, 200/day) with silent drop and ops alert on bursts; unknown-sender menu limited to N bot replies per day (cost control and spam control); messages older than 10 minutes cannot trigger actions.
9. **No AI actions.** No AI on prices, KYC, payouts, refunds. Ask Vergeo answers are read-only and carry the existing quotas and the $15/month AI kill switch.
10. **Staging first.** Staging allowlist = King's numbers only (`STAGING_OUTBOUND_ALLOWLIST`). Production allowlist widens in steps: King's number, then pilot vendors (vendor persona first, because their volume is the cost driver and the value is highest), then customers.

## 5. Cost model

### 5.1 What Meta charges (verified against Meta's pricing page; rates from third parties)

- Zambia (+260) is in Meta's **Rest of Africa** band ([Meta pricing](https://developers.facebook.com/docs/whatsapp/pricing/)). Billing follows the recipient's country code, per **delivered** message.
- **Service messages** (free-form replies inside the 24h window after the user messaged): first **1,000 per business phone number per month free**, then billed from **1 Oct 2026**.
- **Utility templates sent inside an open window**: free until 30 Sep 2026, **charged from 1 Oct 2026**. So there is no longer a free ride for sending order updates while the window is open.
- Free entry point: a customer arriving via a Click-to-WhatsApp ad gets free replies and free utility for up to 7 days.
- Meta updates the USD card quarterly (1 Jan, 1 Apr, 1 Jul, 1 Oct).

Rest of Africa USD planning rates (**not on Meta's page itself; from aggregator sites that agree with each other, re-check Meta's official USD rate-card CSV before launch**): marketing **$0.0225**, utility / authentication / service **$0.0040** ([Calypso](https://www.calypso.so/whatsapp-api-pricing/rest-of-africa), [Nonito](https://www.nonito.io/whatsapp-business-api-pricing)). One aggregator ([Gallabox](https://docs.gallabox.com/pricing-and-billing/whatsapp-pricing/rate-card)) shows $0.0259 / $0.0046 (about 15% higher); sources also disagree on whether service is charged at the utility rate after the free tier. The model below uses the lower pair and shows the high case. This replaces the older "about $0.006" figures in phase2-design.

Open item for King/Ops: download the current USD rate card from WhatsApp Manager (Billing → Rate card) and attach the CSV to the Phase A issue so the numbers are confirmed, not assumed.

### 5.2 Assumptions (monthly, 50 vendors, 500 active customers)

- 1,000 orders/month (2 per active customer), 20 per vendor.
- Customer chat: 500 customers start one conversation a month.
- Vendors use the menu ~10 sessions/month each.

### 5.3 Estimate

| Line                                                                                                                                             | Lean design (Flows, buttons, bundled templates)                | Naive design (multi-step chat, one template per state) |
| ------------------------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------- | ------------------------------------------------------ |
| Customer order utility templates                                                                                                                 | 3 per order = 3,000                                            | 5 per order = 5,000                                    |
| Vendor new-order templates                                                                                                                       | 1,000                                                          | 1,000                                                  |
| Vendor weekly summary (50 x 4.3)                                                                                                                 | 215                                                            | 215                                                    |
| Admin digest/alerts, payout/refund notices                                                                                                       | 240                                                            | 300                                                    |
| **Utility total**                                                                                                                                | **4,455 -> $17.82**                                            | **6,515 -> $26.06**                                    |
| Service messages sent (customer chat 4 vs 12 per conversation; vendor sessions 3 vs 9 bot messages; order accept/ready replies 2 vs 4 per order) | 2,000 + 1,500 + 2,000 + 100 = 5,600                            | 6,000 + 4,500 + 4,000 + 300 = 14,800                   |
| Billable service (minus 1,000 free)                                                                                                              | 4,600 -> $18.40                                                | 13,800 -> $55.20                                       |
| Marketing (capped)                                                                                                                               | up to $15.00                                                   | up to $15.00                                           |
| **Total**                                                                                                                                        | **about $36 without marketing, about $51 at the full $15 cap** | **about $81 without marketing, about $96 with it**     |
| At the high rate pair (+15%)                                                                                                                     | about $42 / $58                                                | about $93 / $110                                       |

Reading: the **lean design is roughly $0.04 per order without marketing**; the naive one is more than double. Against the $50/month total platform ceiling (CLAUDE.md), WhatsApp alone could consume the whole budget, so the WhatsApp spend needs its own line and its own guard rather than being hidden in "infra". Recommendation to King: either (a) raise the ceiling to about $75-100 once real order volume exists, or (b) keep marketing at zero until the lean design is measured and use the $15 cap only for review requests.

### 5.4 Design to minimise message count

1. **Flows, not chat.** One Flow replaces 5-8 chat turns (price/stock, add product, return, landmark, vendor interest). A Flow launch is one billed message; screens inside it are free.
2. **Buttons on the template.** Vendor new-order template carries Accept/Decline/Details; the tap opens the window and the confirmation is one session message (not three).
3. **One message per order state that matters.** Merge "order confirmed" and "payment received" into one utility template; drop "shipped" for pickup orders; keep "out for delivery" and "delivered"; ready-for-pickup only for pickup. Everything else is in-app or email.
4. **Prefer email/in-app for non-urgent**: weekly vendor summary defaults to email, WhatsApp only on vendor opt-in; review request default email unless opted into WhatsApp.
5. **Bot replies are terse and batched**: lists instead of one message per row; no "typing" or acknowledgement-only messages; no echoing the menu after every action (a single "Done. Menu?" button).
6. **Window reuse**: queue non-urgent notifications for a person while their window is open and merge into one message (digest) rather than separate templates; since utility in-window is now billed per message, merging is what saves money.
7. **Click-to-WhatsApp ads** (Phase D) open a free 7-day entry window for lead capture and vendor recruitment.
8. **Hard stops (atomic reservation)**: before any billable send the API atomically **reserves** the estimated cost against the cap (counting outstanding unsettled sends); the reservation is settled from delivery statuses or released on failure/expiry. Delivery-only accounting is used only for reconciliation, never for enforcement. A concurrent-batch test near the cap is mandatory. Further: unknown-sender daily reply budget, per-phone daily cap, and an in-app **WhatsApp spend ledger** (`wa_spend_ledger`: category, count, estimated USD from rates in `platform_config`) with alerts at 70% and a hard stop at 100% of a monthly total cap (King sets it; marketing sub-cap $15). Utility/transactional are never blocked by the marketing cap; they are blocked only by a separate, higher emergency cap that falls back to SMS/email and pages ops.
9. **Weekly cost report** from `wa_spend_ledger` reconciled against Meta's billing export (mismatch over 10% = alert).

## 6. Compliance and Meta policy notes

- Business verification done; messaging limit 2,000 business-initiated conversations/day today. Quality rating monitored; yellow = pause marketing, red = pause everything non-transactional.
- Every template keeps the "Reply STOP to opt out." footer. New templates (vendor order buttons, weekly summary, admin alerts, flow launchers) are submitted in English first; templates already approved are listed in `docs/ops/whatsapp-templates.md`.
- Escrow wording stays "held by Convergeo" ("shop at vergeo5.com"); never "MoMo", write "Mobile Money".
- Pay-at-door stays OFF on prod; no "Pay now on your phone" copy until it is live.

## 7. Retiring the D35 WAHA vendor-intake lane

The Add product Flow (3.3) replaces WAHA vendor intake. Retire the lane only when **all** hold:

1. `wa_flow_add_product` live on prod for at least 2 weeks with at least 80% of new vendor listings created through it or the app, and no open S1/S2 bugs.
2. Flow parity with intake: photos, price, stock, category, same pending-approval path, same audit.
3. Vendors informed (one message each, King-approved copy), and intake volume in the last 14 days is near zero.
4. `waha_vendor_intake` flag set off for 7 days with no complaints; then remove: `webhooks_waha_intake.py`, `services/intake` WAHA-specific code, the WAHA intake container/session/secrets, and `docs/ops/waha-vendor-intake.md` (archive). Database intake tables stay (additive-only rule) until a later cleanup migration.
5. **King updates D35** (his action): strike the intake exception and keep Amendment A (Channel posting) as is. D15's ban then covers every inbound/outbound lane except the Channel posting exception. This design does not edit D35.

## 8. Phases

| Phase | Theme                                                                                                                                                                                    | Ships behind flags                 | Gate to next phase                                                                                                                             |
| ----- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| **A** | Foundation: engine, identity, unknown menu, customer read paths + COD confirm, vendor order accept/decline/ready, human handoff, cost ledger                                             | `whatsapp_engine`, `wa_persona_*`  | Staging pass on King's numbers; 1 week of vendor order actions in pilot with zero identity/consent incidents; measured message count per order |
| **B** | Flows + vendor tools: Flows endpoint, price/stock Flow, add product Flow, balance read-only, questions/RFQ reply, weekly summary, customer return and landmark Flows                     | `wa_flow_*`                        | Flow completion rate and cost per vendor per month measured; add-product parity achieved                                                       |
| **C** | Customer extras and admin: tickets/bookings/preferences, alert subscriptions (back in stock, price drop, review request), admin digest/approvals/alerts with step-up, marketing cap live | `wa_marketing`, `wa_persona_admin` | Cost within the cap for a full month; quality rating green                                                                                     |
| **D** | Scale and cleanup: retire WAHA intake, Bemba/Nyanja screens after native review, Click-to-WhatsApp vendor recruitment ads, analytics/funnels, cost optimisation pass                     | per feature                        | King sign-off                                                                                                                                  |

### 8.1 Phase A issues (to be filed after the design review; each has its own PR, one agent per PR)

Common acceptance for all A issues: flag off = no behaviour change and no outbound send; failure-path tests included; money in ngwee; no hardcoded user strings (i18n keys); lint/typecheck/pytest green; no migration without it listed for King's staging-then-prod push.

**A1. Rate card + cost baseline (docs/config).** Attach Meta's current USD rate card; seed `platform_config` rates (`wa_rate_marketing_usd_micro`, `wa_rate_utility_usd_micro`, `wa_rate_service_usd_micro`, free service allowance); update `whatsapp-cloud-api-setup.md` cost section.

- AT: rates are integers (micro-USD), no floats; config change is audited; doc matches the CSV values; phase2-design cost table points to this doc.

**A2. Engine skeleton + inbound routing.** `services/whatsapp/engine`, wamid dedupe table (`wa_events`), message-age guard, per-phone rate limit, `whatsapp_engine` flag, hook into `_process_messages` after the STOP/START handler.

- AT: duplicate wamid is processed once; message older than 10 min triggers no action; flag off leaves current behaviour (STOP/START still work until A6 replaces them); 31st message/minute is dropped and logged masked; invalid signature still 401; phone never appears unmasked in logs.

**A3. Identity resolver + sessions.** Persona resolution per 2.1, `admin_whatsapp_allowlist` table (admin-only RLS), `wa_sessions`, persona flags, dual-role choice.

- AT: unverified phone is unknown; suspended vendor / kyc_tier 0 is not vendor; phone matching two roles prompts choice; vendor number change kills the session; RLS tests: customer/vendor cannot read `wa_sessions` or the allowlist; flag off falls back to unknown; admin needs allowlist AND role.

**A4. Menu registry + reply composer.** Declarative menus with WhatsApp limits enforced (3 buttons, 10 rows, title lengths), session replies via outbox `kind=session` with window check, confirm-token mechanism (single use, hash-bound, 10 min).

- AT: a menu with 4 buttons fails registry validation; session reply after window close is not sent and falls back/records; confirm token cannot be replayed, used by another phone, or used after expiry; all strings come from i18n keys (lint).

**A5. Unknown persona.** Greeting list; Shop link; Track (ref + phone match or signed link); Sell on Convergeo (link to vendor sign-up for now, Flow comes in B); Talk to a person creating a support ticket.

- AT: tracking with wrong phone discloses nothing (same reply as not found); unknown daily reply budget enforced; handoff creates exactly one ticket per conversation per 24h and notifies support; no account data ever returned to unknown.

**A6. Customer read paths + COD confirm + preferences.** My orders (last 5, status), COD acknowledgment via the **new** guarded customer-acknowledgment operation (prerequisite: its own migration, state and expiry, built and tested before A6), per-kind toggles, and **consent snapshot/restore**: the current STOP/START handler overwrites all channels off/on and keeps no prior state, so A6 persists the prior preference snapshot on STOP and restores exactly that snapshot (never enabling anything previously off) on START.

- AT: customer sees only their own orders (cross-customer test); acknowledgment succeeds once, second tap is idempotent, expired window is refused, it never calls `confirm_cod_collection` or posts ledger entries and the customer actor role is never elevated, order above K500 COD is not offered; unverified phone is refused with sign-in link; confirm step required; audit_log row written with actor channel `whatsapp`; STOP then START restores exactly the prior per-channel and per-kind prefs, a person who had email off stays off, and a failed snapshot read means START enables nothing marketing-related.

**A7. Vendor order actions.** New-order template with Accept/Decline/Details buttons, post-accept Ready/Dispatched button, decline reasons; list orders awaiting action.

- AT: vendor can act only on own orders; accept after the 24h window is refused by the guarded function and the chat says so; double tap is idempotent; state machine transitions go through guarded functions (no raw UPDATE, asserted by test); a non-vendor phone tapping the button gets nothing; reminder at 12h is enqueued by the API job (n8n only triggers it).

**A8. Human handoff + admin board.** Support ticket creation from WhatsApp, 24h-window human reply path from the admin inbox (read-only board exists as #1775), SLA timestamps.

- AT: a human reply outside the 24h window is blocked with a template-only option; handoff messages never include other users' data; admin board shows masked numbers.

**A9. Spend ledger + caps.** `wa_spend_ledger`, estimation from rates (A1), 70%/100% alerts, marketing cap and emergency cap, admin tile.

- AT: marketing at 100% of the cap is blocked and transactional still sends; a reservation is taken before send and settled or released from status webhooks; a concurrent batch of senders near the cap never overshoots it (race test); delayed callbacks do not allow overshoot; month rollover resets; kill switch stops marketing instantly; reconciliation alert on a >10% mismatch against an uploaded billing export (manual import is enough in A).

**A10. Staging soak + runbook.** Runbook `docs/ops/whatsapp-engine.md` (flags, kill switches, incident steps, allowlist widening order), staging walk on King's numbers, message-count-per-order measurement report.

- AT: walk covers all three personas and the failure paths above; report states messages per order against the lean target (3 utility + 2 service); runbook reviewed by King before any production allowlist widening.

## 9. Open questions for King

1. Total WhatsApp monthly cap for the first quarter (recommend $60 overall, marketing sub-cap $15) versus the $50 platform ceiling.
2. Admin approvals over WhatsApp: confirm the scope (catalog product and vendor-proposed listing approvals only) and the email step-up code.
3. Customers get COD confirm over WhatsApp (needs verified phone): confirm that is acceptable for Phase A.
4. Is a "Link WhatsApp" step in the app (code sent from the user's phone) wanted for customers in Phase A, or only for vendors (admin-set number)?
5. Template wording and the weekly summary default (email vs WhatsApp).

## 10. Review and rollout

- This document is reviewed by Codex (PR comment `@codex review`) and by an independent reviewer before any issue is started. Findings are fixed in this document first.
- No code, migration, flag change, Meta template submission or production env change ships with this design. Any migration this program adds goes on King's staging-then-prod push list; additive-only rule applies.
