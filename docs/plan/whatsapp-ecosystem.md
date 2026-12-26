# WhatsApp ecosystem — design (20 Dec 2026, design only, no code)

Status: DRAFT for review (Codex review required before any code). Owner: King. Scope: WhatsApp **Cloud API only**. WAHA is not used for any of this (the D35 intake lane is retired by this program, see section 7; D35 Amendment A, Channel posting, is untouched and out of scope).

**Update, 21 Dec 2026 (King):**

- **SMS is dropped** until there are paying customers. Channels are WhatsApp Cloud API, then email. Anywhere this design said "fallback to SMS" now means email. Sign-in codes go over WhatsApp (Authentication template, copy-code button); email and Google sign-in stay as the other ways in. Built in #1698.
- **Review rule until Codex is back (~27 Dec):** WhatsApp, notifications, OTP, orders and migrations merge on Duet SAFE plus Grok Build SAFE at the same head. Payouts, refunds, ledger and Lenco money wait for Codex. UI and copy stay Sonnet plus green CI.
- **Phase A order (section 8.1):** a) vendor "hi" menu and My orders (view, Accept, Ready), b) add a product as a draft listing (photo, name, price) approved in the app, c) My shop (hours, landmark, logo), d) stock plus and minus, e) customer order status and tracking, f) rider jobs and pickup code. Each is one PR behind a flag (default off) and the prod allowlist. Payout, bank and KYC changes never go through WhatsApp.
- Codex's earlier findings on this design (vendor identity binding, COD acknowledgment, STOP/START restore, budget reservation, out-of-window fallback, admin-only vendor approval, dispatcher counts) were all addressed before the first merge (#1835); none is open.

Builds on, and where noted supersedes: `docs/ops/whatsapp-phase2-design.md` (19 Dec), `docs/ops/notification-compliance.md`, `docs/ops/whatsapp-cloud-api-setup.md`, `docs/ops/whatsapp-templates.md`.

Supersedes in phase2-design: the cost table (utility inside an open window is no longer free from 1 Oct 2026, section 5). Everything else in phase2-design (alert subscriptions, three Flows, $15 marketing cap, quiet hours 20:00-07:00) is kept and folded into Phases B and C.

## 1. Goals and non-goals

Goals

- One Convergeo WhatsApp number becomes a working front door for five personas: unknown, customer, verified vendor, courier (company dispatcher or rider), admin.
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
| 3     | courier  | active row in **`wa_courier_bindings`** (admin-enrolled, unique active phone, revocation; section 13) AND rider and company `active`, flag `wa_persona_courier` on                                                                                                                     |
| 4     | customer | `profiles.phone` = sender AND phone verified (phone OTP) AND flag `wa_persona_customer` on                                                                                                                                                                                             |
| 5     | unknown  | anything else (including an in-progress vendor applicant, who gets the onboarding menu, section 14); also the fallback when a flag is off                                                                                                                                              |

- **As built (25 Dec):** vendors use the existing `whatsapp_vendor_numbers` table (admin-bound, #1939). A number with any role counts as recognised even while that role's menu is off, so it never sees "Sell on Convergeo". If a check cannot run (database or sign-in service down), the message goes to a person; nobody is treated as unknown by mistake.
- A phone that is both vendor and customer gets a one-time "Shopping or my shop?" choice, remembered in the session, switchable from the menu footer.
- A phone number is a weak credential (SIM swap, recycled numbers). Mitigations: `vendors.whatsapp_msisdn` is an owner-editable storefront contact number (`patch_vendor_profile`) and is **never** used for identity; vendors are bound only by an admin-enrolled `wa_vendor_bindings` row (unique active phone, enrolled by admin after KYC with a one-time code proving the vendor controls the number, revoked on vendor suspension, number change or admin action, which also kills sessions); customers can re-link from the app ("Link WhatsApp", code sent from their phone) and links older than 90 days require re-confirmation before any state-changing action; any action beyond read-only gets a confirm step (section 4); a number change on a profile or vendor invalidates sessions immediately and emails the account.
- Unknown senders can never read account data. Order tracking for unknown senders is by order reference **plus** the phone on the order, or a signed link, never by reference alone.

### 2.2 Sessions and state

`wa_sessions(phone_hash, persona, node, pending_action jsonb, confirm_token_hash, expires_at, last_inbound_at)`. Sessions expire at 24h (the service window) or 30 minutes idle for pending confirms. **As built (25 Dec):** the phone is plain text in service-role-only tables, like the existing WhatsApp tables, because it is matched on every message and hashing so few possible numbers hides little; the replay table holds no phone at all, and rows are removed when the number or account goes and by a daily purge. Logs carry masked numbers only (`mask_recipient`). Window-open state is derived from `last_inbound_at`.

### 2.3 WhatsApp Flows

- Flows are Meta-hosted forms. Definitions are JSON in the repo (`infra/whatsapp/flows/*.json`), versioned, published to Meta by a documented script, never edited in Meta's UI only.
- Data endpoint `POST /webhooks/whatsapp/flows` implements Meta's encryption: RSA-OAEP (SHA-256) wrapped AES-128-GCM request, response encrypted with the flipped IV, plus the `ping` health action. Private key in env (`WHATSAPP_FLOWS_PRIVATE_KEY`), never in the repo; key rotation documented.
- `flow_token` = HMAC-signed `{profile_or_vendor_id, flow, nonce, exp}`, 15 min lifetime, single use on submit. The endpoint re-resolves identity from the token and refuses if the persona flag is off.
- Per-field server validation (Pydantic strict), per-phone rate limit, no PII in logs, idempotent submit.
- A Flow can be launched from an open-window interactive message (priced as a service message) or from a utility template with a Flow button when out of window (priced as that utility message). **Flows have no extra fee.**
- Latency budget: Flow screens answer < 1.5s p95; the endpoint must not call slow third parties inline.

### 2.4 Flags (all default OFF, fail closed, admin-write, audited in `config_audit`)

`whatsapp_engine` (master) · `wa_persona_customer|vendor|admin|unknown` · `wa_flow_<name>` per Flow · `wa_marketing` (separate from everything) · existing env switches `WHATSAPP_SEND_ENABLED` / `WHATSAPP_PROD_ALLOWLIST` remain the outermost kill switch, so nothing reaches real users until King widens the allowlist. `whatsapp_inbound` must be on before `whatsapp_engine`: messages the engine keeps for a person go to that inbox.

## 3. Menus per persona

WhatsApp limits shape the menus: reply buttons max 3 (20-char titles), list messages max 10 rows, Flows for anything with more than two inputs. Every menu node has "0 Main menu" and "Talk to a person". Every node that mutates data shows a confirm step.

### 3.1 Unknown (public)

Entry greeting: one interactive list, no account data.

1. **Shop**: deep link to the customer app/category, or "Ask Vergeo" product Q&A (existing RAG, guest quota 3/day, no actions).
2. **Track an order**: asks for order reference; answers only if the phone matches the order's phone, else sends a sign-in/track link.
3. **Sell on Convergeo**: starts the WhatsApp vendor onboarding in section 14 (Flow, location pin, photos, draft storefront, KYC by secure app link only). Hidden from recognised numbers (bound vendors, applicants, couriers, admins). Phase A links to the web sign-up; the Flow arrives in Phase B.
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
- **Weekly summary**: **email by default**; WhatsApp utility template only if the vendor opts in (orders, earnings released, low stock). Opt-out per vendor.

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
6. **Marketing cap**: $15/month, kill switch in `platform_config`, enforced from a spend ledger (section 5.4). Marketing falls back to email only if the person opted into email. Frequency: max 1 per person per day, 3 per week. If Meta quality rating goes yellow or red, all marketing pauses automatically and ops is alerted.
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

Rest of Africa USD rates, **confirmed on 20 Dec 2026 against Meta's official USD list-rates file** ("Cost per message in USD ... effective October 1, 2026", linked from [Meta's pricing page](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing)): marketing **$0.0225**, utility **$0.0040**, authentication **$0.0040**, service **$0.0040** (authentication-international n/a). Meta's published "USD rates effective Jan. 1, 2027" file shows the same Rest of Africa row, so no change is scheduled for 1 January. Zambia (+260) is mapped to Rest of Africa. Utility volume tiers start at the list rate up to 100,000 messages a month, so no discount applies at our volumes. The aggregator figures that disagreed (Gallabox $0.0259 / $0.0046) are superseded; the high-rate case in section 16 is now only a safety margin. Per-message billing, the 1,000 free service messages per number per month, and service charging from 1 Oct 2026 are as Meta's page states.

Resolved (20 Dec): the official CSV was checked (WhatsApp Manager's Insights page shows usage only, so the rate card comes from Meta's public pricing page). A1 still attaches the file to the issue and seeds `platform_config` from it.

> **Update:** the per-order message map in section 11 and the per-order costs at 100 and 1,000 orders in section 16 refine this section; where they differ, section 16 wins.

### 5.2 Assumptions (monthly, 50 vendors, 500 active customers)

- 1,000 orders/month (2 per active customer), 20 per vendor.
- Customer chat: 500 customers start one conversation a month.
- Vendors use the menu ~10 sessions/month each.

### 5.3 Estimate

| Line                                                                                                                                             | Lean design (Flows, buttons, bundled templates)                                                                                                | Naive design (multi-step chat, one template per state) |
| ------------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------ |
| Customer order utility templates                                                                                                                 | 3 per order = 3,000                                                                                                                            | 5 per order = 5,000                                    |
| Vendor new-order templates                                                                                                                       | 1,000                                                                                                                                          | 1,000                                                  |
| Vendor weekly summary (50 x 4.3)                                                                                                                 | 215                                                                                                                                            | 215                                                    |
| Admin digest/alerts, payout/refund notices                                                                                                       | 240                                                                                                                                            | 300                                                    |
| **Utility total**                                                                                                                                | **4,455 -> $17.82**                                                                                                                            | **6,515 -> $26.06**                                    |
| Service messages sent (customer chat 4 vs 12 per conversation; vendor sessions 3 vs 9 bot messages; order accept/ready replies 2 vs 4 per order) | 2,000 + 1,500 + 2,000 + 100 = 5,600                                                                                                            | 6,000 + 4,500 + 4,000 + 300 = 14,800                   |
| Billable service (minus 1,000 free)                                                                                                              | 4,600 -> $18.40                                                                                                                                | 13,800 -> $55.20                                       |
| Marketing (capped)                                                                                                                               | up to $15.00                                                                                                                                   | up to $15.00                                           |
| **Total**                                                                                                                                        | **about $36 without marketing, about $51 at the full $15 cap** (superseded by section 16: about $43 and $58 once courier dispatch is included) | **about $81 without marketing, about $96 with it**     |
| At the high rate pair (+15%)                                                                                                                     | about $42 / $58                                                                                                                                | about $93 / $110                                       |

Reading: the **lean design is roughly $0.04 per order without marketing**; the naive one is more than double. Against the $50/month total platform ceiling (CLAUDE.md), WhatsApp alone could consume the whole budget, so the WhatsApp spend needs its own line and its own guard rather than being hidden in "infra". Recommendation to King: either (a) raise the ceiling to about $75-100 once real order volume exists, or (b) keep marketing at zero until the lean design is measured and use the $15 cap only for review requests.

### 5.4 Design to minimise message count

1. **Flows, not chat.** One Flow replaces 5-8 chat turns (price/stock, add product, return, landmark, vendor interest). A Flow launch is one billed message; screens inside it are free.
2. **Buttons on the template.** Vendor new-order template carries Accept/Decline/Details; the tap opens the window and the confirmation is one session message (not three).
3. **One message per order state that matters.** Merge "order confirmed" and "payment received" into one utility template; drop "shipped" for pickup orders; keep "out for delivery" and "delivered"; ready-for-pickup only for pickup. Everything else is in-app or email.
4. **Prefer email/in-app for non-urgent**: weekly vendor summary defaults to email, WhatsApp only on vendor opt-in; review request default email unless opted into WhatsApp.
5. **Bot replies are terse and batched**: lists instead of one message per row; no "typing" or acknowledgement-only messages; no echoing the menu after every action (a single "Done. Menu?" button).
6. **Window reuse**: queue non-urgent notifications for a person while their window is open and merge into one message (digest) rather than separate templates; since utility in-window is now billed per message, merging is what saves money.
7. **Click-to-WhatsApp ads** (Phase D) open a free 7-day entry window for lead capture and vendor recruitment.
8. **Hard stops (atomic reservation)**: before any billable send the API atomically **reserves** the estimated cost against the cap (counting outstanding unsettled sends); the reservation is settled from delivery statuses or released on failure/expiry. Delivery-only accounting is used only for reconciliation, never for enforcement. A concurrent-batch test near the cap is mandatory. Further: unknown-sender daily reply budget, per-phone daily cap, and an in-app **WhatsApp spend ledger** (`wa_spend_ledger`: category, count, estimated USD from rates in `platform_config`) with an alert to King at 80% and a hard stop at 100% of the $60 monthly total cap (King, 20 Dec; marketing sub-cap $15). Utility/transactional are never blocked by the marketing cap; they are blocked only by a separate, higher emergency cap that falls back to email and pages ops.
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

| Phase | Theme                                                                                                                                                                                                                                                                              | Ships behind flags                 | Gate to next phase                                                                                                                             |
| ----- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| **A** | Foundation: engine, identity (incl. courier binding), unknown menu, customer read paths, vendor order accept/decline/ready, **code verification by reply (pickup + delivery)**, **courier job offer to delivery, non-cash**, human handoff, cost ledger (needs #1829 merged first) | `whatsapp_engine`, `wa_persona_*`  | Staging pass on King's numbers; 1 week of vendor order actions in pilot with zero identity/consent incidents; measured message count per order |
| **B** | Flows + vendor tools: **COD acknowledgment, courier cash Flow and remittance (money gate)**, **WhatsApp vendor onboarding**, Flows endpoint, price/stock Flow, add product Flow, balance read-only, questions/RFQ reply, weekly summary, customer return and landmark Flows        | `wa_flow_*`                        | Flow completion rate and cost per vendor per month measured; add-product parity achieved                                                       |
| **C** | Customer extras and admin: tickets/bookings/preferences, alert subscriptions (back in stock, price drop, review request), admin digest/approvals/alerts with step-up, marketing cap live                                                                                           | `wa_marketing`, `wa_persona_admin` | Cost within the cap for a full month; quality rating green                                                                                     |
| **D** | Scale and cleanup: retire WAHA intake, Bemba/Nyanja screens after native review, Click-to-WhatsApp vendor recruitment ads, analytics/funnels, cost optimisation pass                                                                                                               | per feature                        | King sign-off                                                                                                                                  |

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

**A6. Customer read paths + COD confirm + preferences.** My orders (last 5, status), COD acknowledgment (decided in Phase A, King 20 Dec) plus a customer "Link WhatsApp" step in the app, via the **new** guarded customer-acknowledgment operation (prerequisite: its own migration, state and expiry, built and tested before A6), per-kind toggles, and **consent snapshot/restore**: the current STOP/START handler overwrites all channels off/on and keeps no prior state, so A6 persists the prior preference snapshot on STOP and restores exactly that snapshot (never enabling anything previously off) on START.

- AT: customer sees only their own orders (cross-customer test); acknowledgment succeeds once, second tap is idempotent, expired window is refused, it never calls `confirm_cod_collection` or posts ledger entries and the customer actor role is never elevated, order above K500 COD is not offered; unverified phone is refused with sign-in link; confirm step required; audit_log row written with actor channel `whatsapp`; STOP then START restores exactly the prior per-channel and per-kind prefs, a person who had email off stays off, and a failed snapshot read means START enables nothing marketing-related.

**A7. Vendor order actions.** New-order template with Accept/Decline/Details buttons, post-accept Ready/Dispatched button, decline reasons; list orders awaiting action.

- AT: vendor can act only on own orders; accept after the 24h window is refused by the guarded function and the chat says so; double tap is idempotent; state machine transitions go through guarded functions (no raw UPDATE, asserted by test); a non-vendor phone tapping the button gets nothing; reminder at 12h is enqueued by the API job (n8n only triggers it).

**A8. Human handoff + admin board.** Support ticket creation from WhatsApp, 24h-window human reply path from the admin inbox (read-only board exists as #1775), SLA timestamps.

- AT: a human reply outside the 24h window is blocked with a template-only option; handoff messages never include other users' data; admin board shows masked numbers.

**A9. Spend ledger + caps.** `wa_spend_ledger`, estimation from rates (A1), 80% alert to King and 100% stop ($60 total, $15 marketing), marketing cap and emergency cap, admin tile.

- AT: marketing at 100% of the cap is blocked and transactional still sends; a reservation is taken before send and settled or released from status webhooks; a concurrent batch of senders near the cap never overshoots it (race test); delayed callbacks do not allow overshoot; month rollover resets; kill switch stops marketing instantly; reconciliation alert on a >10% mismatch against an uploaded billing export (manual import is enough in A).

**A10. Staging soak + runbook.** Runbook `docs/ops/whatsapp-engine.md` (flags, kill switches, incident steps, allowlist widening order), staging walk on King's numbers, message-count-per-order measurement report.

- AT: walk covers all five personas and the failure paths above; report states messages per order against the section 16.1 targets per order type; runbook reviewed by King before any production allowlist widening.

**A11. Code verification by WhatsApp reply (pickup and delivery).** Prerequisite: PR #1829 (#1825) merged. Shared `verify_courier_pickup` and delivery handover verification called identically from web, app and WhatsApp (`PICKUP 4821`, `DELIVERED 482913`); 5-attempt lock recorded before compare; actor must be the assigned rider; audit rows with channel.

- AT: web and WhatsApp call the same function (test asserts one code path); wrong rider phone refused with a neutral reply; 5 wrong attempts lock and alert admin, a 6th correct attempt still fails; concurrent attempts cannot exceed 5 (race test); expired or rotated code refused; guessed digits never logged; delivery code on a COD order does NOT book delivery without the cash step (Phase B) and says so; buyer sees the code (regression for #1825).

**A12. Courier persona and job offers (non-cash).** `courier_riders`, `wa_courier_bindings`, persona resolution, `courier_job_offer` and `courier_job_assigned` templates, dispatcher vs direct-to-driver offers (max 3 sequential, 10 min expiry), accept/decline through the guarded dispatch transitions, problem-at-pickup and buyer-not-answering/refused buttons.

- AT: first accept wins and a second accept is idempotent; offer to a suspended rider refused; offers respect the cash cap and zone; an expired offer cannot be accepted; customer address revealed only after accept and only to the accepted rider; courier cannot read other riders' or companies' jobs (RLS and handler tests); a failed or refused delivery moves the order through the existing failed/return lane via guarded transitions; admin alert after 3 missed offers.

**A13. Order message map templates and copy.** Register the section 11 templates **and every W step's fallback template** (window rule above: `courier_picked_up`, `courier_job_assigned`, vendor-ready and assigned-rider notices) (names, variables, buttons) in the template registry, submit new ones to Meta in English, merge confirmed+paid, apply the COD wording fix; no handler hardcodes strings.

- AT: a W step triggered from the app with a closed window sends its fallback template (or nothing in WhatsApp) and never a session message; an expired W is never queued; every template in section 11 exists in the registry with matching variable and button counts (test); no template carries more than 3 quick-reply buttons; COD templates say cash, never Mobile Money; `pay_at_door` off means no COD template can be sent; messages per order for each type are measured in the staging walk (A10 report).

## 9. Open questions for King

1. ~~Monthly cap~~ **Decided (King, 20 Dec):** $60/month total, of which $15 marketing; alert King at 80%.
2. Admin approvals over WhatsApp: confirm the scope (catalog product and vendor-proposed listing approvals only) and the email step-up code.
3. ~~COD confirm~~ **Decided (King, 20 Dec):** yes, customers confirm cash orders on WhatsApp in Phase A.
4. ~~Link WhatsApp~~ **Decided (King, 20 Dec):** yes, customers get a "Link WhatsApp" step in the app in Phase A.
5. ~~Weekly summary default~~ **Decided (King, 20 Dec):** email by default; WhatsApp only if the vendor opts in. Template wording is reviewed with the templates in A13.
6. ~~Courier model~~ **Decided (King, 20 Dec):** companies via their dispatcher by default with a per-company option to go direct-to-rider; independent riders get jobs directly. King confirms cash remittance in the admin app during the pilot; a finance-admin role comes later.
7. ~~Sell under More…~~ **Decided (King, 20 Dec):** yes, ordinary customers see it under More…
8. ~~Courier API outreach~~ **Decided (King, 20 Dec):** King emails DropSync and Yango Zambia himself.
9. ~~Code formats~~ **Decided (King, 20 Dec):** vendor→rider pickup 4 digits + QR, buyer→rider delivery 6 digits.

## 10. Review and rollout

- This document is reviewed by Codex (PR comment `@codex review`) and by an independent reviewer before any issue is started. Findings are fixed in this document first.
- No code, migration, flag change, Meta template submission or production env change ships with this design. Any migration this program adds goes on King's staging-then-prod push list; additive-only rule applies.

## 11. End-to-end order message map

Legend: **T** = utility template (out of window, billed), **W** = in-window session message (billed after the first 1,000/month), **B** = buttons on that message, **[code]** = a code is carried. "In-app/email" means no WhatsApp message is sent (cost lever). Customer, Vendor, Courier (rider or courier-company dispatcher), Admin. Message counts feed section 16.

**Window rule (applies to every **W** in this section).** A W message may only be sent if the recipient messaged the number in the last 24 hours (`wa_sessions.last_inbound_at`). Many steps are triggered from the app or web (a rider entering a code in the courier app, a vendor tapping Ready in the vendor app) by people who may not have an open window. Every W therefore has a **declared fallback**, chosen at send time by the window check: (1) if the window is open, send the W; (2) otherwise send the step's approved **utility template** where one exists (for rider instructions: `courier_job_assigned` already carries pickup point and the "ask for the code" instruction, and `courier_picked_up` carries drop-off landmark and the delivery-code reminder); (3) otherwise show it **in the app** (the person triggered it there, so the result is already on screen) and write nothing to WhatsApp. An expired session reply is never queued for later. The fallback templates are part of the A13 inventory, and section 16 costs each W at the template rate when the window is likely closed (the 16.1 counts are the in-window case; the closed-window case adds about +1 T per app-triggered step, bounded by the cap in 16.4).

### 11.1 Delivery, Mobile Money (prepaid)

| #   | Step                                    | Customer                                                                            | Vendor                                                                      | Courier                                                                                                                 | Admin |
| --- | --------------------------------------- | ----------------------------------------------------------------------------------- | --------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------- | ----- |
| 1   | Order paid (escrow held)                | **T** `order_confirmed_paid` (merges order confirmed + payment received) B: [Track] | **T** `vendor_new_order` B: [Accept][Decline][Details]                      | -                                                                                                                       | -     |
| 2   | Vendor accepts                          | in-app/email only                                                                   | **W** "Accepted. Tap Ready when packed" B: [Ready][Problem]                 | -                                                                                                                       | -     |
| 3   | Vendor taps Ready                       | -                                                                                   | **W** pickup code **[4-digit + QR image]** "Give this to the rider"         | **T** `courier_job_offer` B: [Accept job][Decline] (to dispatcher or riders, section 13)                                | -     |
| 4   | Courier accepts                         | -                                                                                   | **W** "Rider <first name>, <plate> is on the way"                           | **W** pickup point (name, landmark, GPS pin), "enter the vendor's pickup code" B: [Problem at pickup]                   | -     |
| 5   | Rider enters pickup code (reply or app) | **T** `out_for_delivery` **[6-digit delivery code]** + rider first name B: [Track]  | in-app only                                                                 | **W** "Picked up. Deliver to <landmark>. Ask the buyer for their 6-digit code." B: [Buyer not answering][Buyer refused] | -     |
| 6   | Rider enters buyer's code               | **T** `order_delivered` B: [All good][Report a problem]                             | in-app only                                                                 | **W** "Delivered. Thank you."                                                                                           | -     |
| 7   | Escrow release / payout                 | in-app/email                                                                        | payout notice by existing rules (in-app + email; WhatsApp only if opted in) | -                                                                                                                       | -     |

### 11.2 Pickup (collect from vendor), Mobile Money

| #   | Step                                                                      | Customer                                                       | Vendor                                              | Admin |
| --- | ------------------------------------------------------------------------- | -------------------------------------------------------------- | --------------------------------------------------- | ----- |
| 1   | Paid                                                                      | **T** `order_confirmed_paid`                                   | **T** `vendor_new_order` [Accept][Decline][Details] | -     |
| 2   | Vendor taps Ready                                                         | **T** `order_ready_pickup` **[existing pickup PIN + QR link]** | **W** "Ready. Customer will show a PIN"             | -     |
| 3   | Customer arrives; vendor enters PIN (app/scan, or replies `PICKUP <pin>`) | **W** (only if window open) else in-app "Collected"            | **W** "Collected ✓"                                 | -     |
| 4   | Not collected after N days (config)                                       | **T** `pickup_reminder` once, then auto-cancel per policy      | **T** only if cancelled                             | -     |

### 11.3 Cash on delivery (≤K500, verified phone, `pay_at_door`)

Same as 11.1 plus:

| #   | Step                                | Customer                                                                                                                                               | Vendor | Courier                                                                                                                                                | Admin                              |
| --- | ----------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------ | ------ | ------------------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------- |
| 0   | Order placed, before vendor is told | **T** `cod_confirm` B: [Confirm][Cancel]. No vendor notification until Confirm (new guarded customer acknowledgment, section 3.2, prerequisite for A6) | -      | -                                                                                                                                                      | -                                  |
| 5b  | Pickup code entered                 | **T** `out_for_delivery` **[6-digit code]** "Pay K<amount> in **cash** to the rider" (fixes the Mobile Money wording bug in #1825)                     | -      | **W** "Collect K<amount> in cash, then enter the buyer's code"                                                                                         | -                                  |
| 6b  | Rider completes delivery            | **T** `order_delivered`                                                                                                                                | -      | **Cash Flow**: buyer code + cash amount collected (numeric, ngwee-validated) in one submission. Code alone never books delivery on a COD order (#1623) | alert if amount ≠ order COD amount |
| 8   | Remittance (section 13.4)           | -                                                                                                                                                      | -      | **T** `cash_remit_reminder` B: [I have remitted] opens Flow with Mobile Money reference                                                                | digest of open balances            |

### 11.4 Events (tickets)

| #   | Step                        | Customer                                                                                | Organiser (vendor)                                                     | Admin |
| --- | --------------------------- | --------------------------------------------------------------------------------------- | ---------------------------------------------------------------------- | ----- |
| 1   | Ticket paid                 | **T** `ticket_issued` with ticket QR image + event details                              | none per sale                                                          | -     |
| 2   | 24h before                  | **T** `event_reminder`                                                                  | **T** `event_sales_digest` once daily at 18:00 only on days with sales | -     |
| 3   | Entry                       | scanned in the vendor app (dynamic QR); not WhatsApp                                    | -                                                                      | -     |
| 4   | Event cancelled / postponed | **T** `event_changed_refund` B: [See options] (refund per `event-money-hold-policy.md`) | **T** confirmation                                                     | alert |
| 5   | Ticket transfer             | link opens app; no ownership change in chat                                             | -                                                                      | -     |

### 11.5 Services (RFQ and booking)

| #   | Step                     | Customer                                                                          | Vendor                                                                                               | Admin       |
| --- | ------------------------ | --------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------- | ----------- |
| 1   | RFQ posted (app or Flow) | W if via chat, else in-app                                                        | **T** `rfq_new` to matching vendors, capped at 5 vendors per RFQ, B: [Quote][Skip]. Quote opens Flow | -           |
| 2   | Quote submitted          | **T** `quote_received` B: [View quotes] (batched: one message per 30 min per RFQ) | W "Quote sent"                                                                                       | -           |
| 3   | Customer accepts         | **T** `booking_confirmed`                                                         | **T** `quote_accepted` (or W if window open)                                                         | -           |
| 4   | 24h before               | **T** `booking_reminder`                                                          | **T** `booking_reminder`                                                                             | -           |
| 5   | Completed                | review request (email default)                                                    | payout by existing rules                                                                             | -           |
| 6   | No quotes in 24h         | in-app/email                                                                      | -                                                                                                    | digest line |

### 11.6 Failure paths

| Case                                                                | What happens                                                                                    | Customer                                                   | Vendor                                                                        | Courier                                                          | Admin                                                           |
| ------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------- | ---------------------------------------------------------- | ----------------------------------------------------------------------------- | ---------------------------------------------------------------- | --------------------------------------------------------------- |
| Vendor does not answer                                              | 12h reminder, 24h expiry (existing windows)                                                     | **T** `order_cancelled_refund` at expiry                   | **T** `vendor_order_reminder` [Accept][Decline] at 12h; **T** `order_expired` | -                                                                | repeat offenders in digest                                      |
| Vendor declines                                                     | guarded decline, refund via existing path                                                       | **T** `order_declined_refund`                              | W confirm                                                                     | -                                                                | -                                                               |
| Courier does not answer                                             | offer expires in 10 min, next candidate; max 3 offers                                           | **no message**                                             | **W** "Looking for a rider" only after the 2nd miss                           | offers expire silently                                           | **T** `ops_alert` [Open dispatch] after 3 misses; manual assign |
| Courier declines                                                    | same as above                                                                                   | -                                                          | -                                                                             | -                                                                | -                                                               |
| Problem at pickup (not ready, wrong or missing item, vendor closed) | rider picks a reason; job paused 15 min                                                         | -                                                          | **W/T** `pickup_problem` B: [Fix now][Cancel order]                           | **W** "Vendor notified"                                          | alert if unresolved                                             |
| Pickup code wrong 5 times                                           | lock for the order; code rotated by vendor in app only                                          | -                                                          | **W** "Code locked. Generate a new one in the app"                            | **W** "Locked. Call dispatcher"                                  | alert                                                           |
| Buyer not answering                                                 | rider taps [Buyer not answering]; 2 attempts / 30 min                                           | **T** `delivery_attempt_failed` B: [I'm ready][Reschedule] | in-app                                                                        | **W** attempt logged                                             | -                                                               |
| Failed delivery, return to vendor                                   | rider taps [Return to vendor]; order moves to failed/return lane; delivery-fee rules per policy | **T** `delivery_failed_options`                            | **T** `return_to_vendor`                                                      | **W** "Return to <vendor>, vendor enters pickup code to receive" | alert; refund decision                                          |
| Buyer refuses at the door / wrong item at delivery                  | rider taps [Buyer refused] + reason (wrong item, damaged, changed mind) + optional photo        | **W/T** "We have logged this" with link to Return Flow     | **T** `delivery_refused`                                                      | **W** "Return the parcel"                                        | alert if wrong item or damaged; opens dispute lane              |
| Buyer code wrong 5 times                                            | lock; rider told to call dispatcher; ops can verify by photo proof as today                     | -                                                          | -                                                                             | **W** locked                                                     | alert                                                           |
| Return after delivery (wrong item reported later)                   | Return Flow (existing lane functions)                                                           | W confirmation                                             | **T** `return_requested` B: [Accept][Dispute]                                 | -                                                                | disputes board                                                  |

## 12. Codes (pickup and delivery)

Prerequisite: **#1825** (buyer never sees the delivery code and cash orders say "pay by Mobile Money") is already fixed in **PR #1829**; it must merge before any code work here. Related: **#1623** (cash not booked when the handover code is used alone) and **#1811** (buyer delivery PIN and COD cap).

| Code                              | From → to                                                     | Format                                        | Where entered                                                                                                         | Server function                                       |
| --------------------------------- | ------------------------------------------------------------- | --------------------------------------------- | --------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------- |
| **Pickup code** (vendor → rider)  | vendor's order page and the vendor's "Ready" WhatsApp message | 4 digits **plus QR**                          | rider enters it in the courier web/app, scans the QR in the courier web/app, **or replies `PICKUP 4821` in WhatsApp** | one `verify_courier_pickup(order_id, rider_id, code)` |
| **Delivery code** (buyer → rider) | buyer's order page and the `out_for_delivery` message         | 6 digits (existing `dispatch_handover_codes`) | rider enters it in the courier web/app **or replies `DELIVERED 482913`**                                              | the existing handover verification, extended          |

Rules (the WhatsApp reply is just another client of the same server check):

1. **Same check, any channel.** The WhatsApp handler only parses the reply and calls the same function the web/app calls. No logic is duplicated, so behaviour cannot drift.
2. **Bound to the right actor.** The sender must be the rider on the accepted dispatch (rider binding, section 13) and the order must be in the correct state; a code typed by anyone else is refused without revealing whether it was close.
3. **Attempt limits.** At most 5 wrong attempts per order per code type (same shape as the existing pickup PIN lock, `PIN_LOCK_MAX_FAILURES = 5`, attempt recorded **before** comparing, advisory-locked per order). With 4 digits and 5 tries, a guess succeeds with probability 5 in 10,000, which is why the code is also bound to the assigned rider and expires. After the lock, only ops (admin app) or the code's owner (vendor re-issues in the app) can unlock; locks alert admin.
4. **Expiry and rotation.** The pickup code lives until the dispatch is cancelled or picked up; re-issue rotates it and invalidates the old one. Delivery codes are never re-sent to the rider; only to the buyer.
5. **Hashing.** Codes are stored hashed where feasible (as pickup PINs already are); the delivery code stays retrievable only to the buyer's authenticated view and the template send.
6. **Audit.** Every attempt (masked phone, channel `whatsapp` or `web`, outcome class, never the guessed digits) and every success writes to `wa_events` and the existing dispatch/order audit log through the guarded transition. Delivery by code never skips escrow rules; COD still needs the cash step (11.3).
7. **QR in WhatsApp.** A QR cannot be scanned from inside a chat, so WhatsApp riders use the 4 digits; the QR image is for the vendor-to-rider handover on the courier web/app and for printing.
8. **Anti-phishing.** Messages say "Only enter this code when the parcel is in your hands"; the buyer template never asks the buyer to forward the code in WhatsApp.

## 13. Courier role

### 13.1 Accounts

- **Courier companies** are the existing admin-managed `courier_partners` (+ zones). **Riders** are new `courier_riders` rows belonging to a company (or "independent"), each with a WhatsApp number.
- Persona 5, **courier**, resolves from a dedicated **`wa_courier_bindings`** table (admin-enrolled, unique active phone, revocation, same rules as `wa_vendor_bindings`), AND rider `active`, company `active`, flag `wa_persona_courier`. Suspension kills sessions immediately.
- Roles inside a company: `dispatcher` (sees all company jobs, assigns riders) and `rider`. A solo operator is both.

### 13.2 Job offer and acceptance

- **Dispatcher model (default for courier companies; King, 20 Dec):** each company has a per-company setting `dispatch_mode` = `dispatcher` (default) or `direct_to_rider`, switchable by admin. **Independent riders always receive jobs directly.** the API sends **one** `courier_job_offer` template to the company's dispatcher number with [Accept job][Decline]; the dispatcher assigns a rider in the courier web portal (`courier.vergeo5.com`, spec exists) or replies `ASSIGN <rider>`; the rider then receives one `courier_job_assigned` template. This costs 2 templates per job, not one per rider.
- **Direct-to-driver model (independents, and companies set to `direct_to_rider`):** offers go sequentially to the best candidate (zone match, current cash exposure under cap, rating), 10-minute expiry, max 3 offers per job. Broadcasting to many riders at once is not used because each offer is a billed template.
- **Job card** (`courier_job_offer`): order ref, pickup point (vendor trade name + landmark + area), drop-off area (not the full address until accepted), parcel size, delivery fee, COD amount if any, expected pickup time. Buttons [Accept job][Decline]. Accept calls the guarded `requested → accepted` dispatch transition; the first accept wins (idempotent).
- Customer phone and full address are revealed only after acceptance and only to the accepted rider, as today.
- Job states stay exactly the existing dispatch machine: requested → accepted → picked_up → delivered, with failed/cancelled.

### 13.3 Courier menu (list ≤10 rows)

Active job · Offers waiting · Report a problem · Cash I hold · Remit cash · My earnings · Talk to dispatcher · More…

### 13.4 Cash remittance tracking (COD)

- Every COD delivery posts a **courier cash obligation** through a guarded courier-actor function (never `confirm_cod_collection` as admin; this is a new narrow actor path and is a **money review gate**: Sonnet reviewer plus Codex plus King's word).
- Balance per rider and per company = cash collected − cash remitted. Existing `courier_cash_cap_ngwee` and `assert_within_cash_cap` already block new COD jobs over the cap; WhatsApp shows the balance and refuses COD offers over the cap.
- Remittance: rider submits the Mobile Money reference and amount through the Remit Flow; the row is **pending** until an admin confirms receipt in the admin app (never auto-confirmed from chat). Reminder (`cash_remit_reminder`) if a balance is older than 24h; admin digest lists balances over the cap or older than 48h. The 09:30 n8n payout-prep report includes it.

### 13.5 Delivery API research (Zambia)

Decision D16 says no courier API integrations in v1 and reserves `integration_kind='api'` for later (TownStar / Yango / Platinum). Findings:

- **Yango Delivery** lists Zambia as a market and offers an API (create delivery claim, check status, cancel) with a business-account token, but the public docs do not say how a Zambian business account is opened and Zambia's page only mentions "integrations" ([Ordering.co](https://www.ordering.co/integrations/yango-delivery/), [Afro.tools summary](https://afro.tools/providers/yango)). Local coverage describes Yango Delivery in Lusaka as express delivery using local partner couriers rather than its own vehicles ([ZambiaNews365](https://zambianews365.com/launch-of-the-new-yango-deli-service-in-lusaka/)); that article is old, so the current status needs confirming. Treat as "ask Yango's Zambia team".
- **DropSync** (Lusaka on-demand delivery and merchant logistics) advertises a **dispatch API** and rider/merchant sign-up ([dropsyncz.com](https://www.dropsynczm.com/)). **Rushbox** lists "custom APIs" without detail ([rushboxcourier.com](https://www.rushboxcourier.com/)). No documented public API was found for other Lusaka couriers ([Brabys directory](https://www.brabys.com/zm/lusaka/courier-companies)).
- **Conclusion:** WhatsApp-first (dispatcher and rider flows above) until a courier confirms API docs and terms in writing. The adapter seam (`integration_kind='api'`) stays reserved; when a provider is ready, the API adapter creates the claim and the same dispatch state machine and the same codes apply (provider-driven status updates map to guarded transitions). King action (he will email DropSync and Yango Zambia, 20 Dec): API docs, sandbox and per-delivery pricing.

## 14. Vendor onboarding via WhatsApp

Recognised numbers never see "Sell on Convergeo" on the main menu: a number that is a bound vendor, an in-progress applicant, a courier or an admin gets its own menu only. **Ordinary customers see "Sell on Convergeo" under More…** (King, 20 Dec), which starts the same onboarding.

| #   | Step                                  | What the person sees                                                                                                                              | Server work                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| --- | ------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | They send "Hi" from an unknown number | **W** greeting list: Shop, Track, **Sell on Convergeo**, Talk to a person                                                                         | unknown persona; reply budget applies                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| 2   | Tap Sell                              | **W** Flow launch: "Tell us about your shop"                                                                                                      | creates `vendor_applications` row bound to the sender (inbound from Meta proves possession of the number)                                                                                                                                                                                                                                                                                                                                                                     |
| 3   | Shop Flow                             | business name, **category dropdown** (from categories), what you sell (up to 10 product lines: name, price, stock, optional), opening hours, town | validation; products become **draft** proposed products / listings (pending catalog approval path), invisible and unbuyable                                                                                                                                                                                                                                                                                                                                                   |
| 4   | Location                              | **W** `location_request_message` "Send your shop location" button; they send a WhatsApp location pin (or type a landmark)                         | stores GPS + landmark on the application                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| 5   | Branding                              | **W** "Send your logo and 3 photos of your shop or products" (image messages in the 24h window); one **W** acknowledgement after the 4th image    | server fetches media from Meta, scans (existing `imagecheck`), uploads to Cloudinary under the vendor folder; no AI photo edits                                                                                                                                                                                                                                                                                                                                               |
| 6   | Draft storefront                      | **W** link to a private preview page + buttons [Looks good][Change]                                                                               | preview built from drafts; [Change] reopens the Flow prefilled                                                                                                                                                                                                                                                                                                                                                                                                                |
| 7   | KYC                                   | **W** "Verify your business in the app" with a **one-time secure link** (short-lived, bound to the application and phone)                         | **KYC, ID and payout details are never collected in WhatsApp**; forms in the vendor app only                                                                                                                                                                                                                                                                                                                                                                                  |
| 8   | Admin approval                        | -                                                                                                                                                 | admin gets an `ops_alert` with only an **[Open in admin]** link. **The vendor decision is a KYC decision and happens only in the admin app** (existing `patch_vendor_kyc_status` with its review checklist and document evidence). There is no approve or reject button in WhatsApp for vendors. After app-side approval, admin explicitly **enrols the `wa_vendor_bindings` row** for the applicant number from the application screen; listings stay draft until KYC passes |
| 9   | Welcome                               | **T** `vendor_approved` [Open seller menu] (out of window)                                                                                        | persona flips to vendor; the seller menu (3.3) replaces the public menu                                                                                                                                                                                                                                                                                                                                                                                                       |

Failure paths: applicant goes quiet 48h → one **T** nudge (utility, about their own application) then stop; rejected → **T** with reason category and app link; duplicate number or business → admin queue; abusive or repeated applications → rate limit and block list. Messages per applicant: about 7 W + 1 to 2 T.

## 15. Menu design within WhatsApp limits

Hard limits used as design constraints: reply buttons **≤3** (title ≤20 chars); list message **≤10 rows total** across sections (row title ≤24, description ≤72), list-open button label ≤20 chars; body ≤1,024 chars; template quick-reply buttons ≤3 used per template here. Menus are declarative in the registry and a unit test rejects any menu that breaks a limit.

Pattern: **≤9 rows + "More…"**. "More…" launches a **Flow** (Flows have no 10-row limit and screens are free), containing the remaining actions as a dropdown/radio list plus search. Frequent actions never live behind More.

| Persona  | Main list (≤10 rows)                                                                                                 | "More…" Flow contains                                                                       |
| -------- | -------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------- |
| Unknown  | Shop · Track an order · Sell on Convergeo · Talk to a person                                                         | n/a                                                                                         |
| Customer | My orders · Track · Confirm cash order · Returns · Tickets · Bookings · Preferences · Shop · More…                   | **Sell on Convergeo**, Talk to a person, language, help topics, delete my data request link |
| Vendor   | Orders · Price and stock · Add product · My balance · Questions and RFQs · Weekly summary · Talk to a person · More… | store hours, branches, bundles/offers status, help                                          |
| Courier  | Active job · Offers waiting · Report a problem · Cash I hold · Remit cash · Talk to dispatcher · More…               | earnings, history, availability on/off                                                      |
| Admin    | Today's digest · Approvals · Alerts · Cash balances · Reconciliation · More…                                         | search order, vendor lookup links (open in admin)                                           |

Interaction rules: one question per message; a message with an action has ≤3 buttons; destructive actions use a confirm step; every screen ends with "0 Menu" (a button on the last message, not a separate message); typed keywords are accepted as shortcuts (`MENU`, `HELP`, `STOP`, `START`, `PICKUP <code>`, `DELIVERED <code>`, `ASSIGN <rider>`) so a rider on a 3G connection can reply without opening a Flow.

## 16. Cost model per order and at 100 / 1,000 orders

Rates (official Meta USD list rates, effective 1 Oct 2026, checked 20 Dec; see 5.1): utility/authentication/service **$0.0040**, marketing **$0.0225**; first **1,000 service messages per number per month are free**; utility in window is billed. Zambia is in the Rest of Africa band.

### 16.1 Messages per order (lean design, from section 11)

| Order type                                                         | Templates (T)                                                             | In-window (W)                                                                                                           | Cost before free tier      |
| ------------------------------------------------------------------ | ------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------- | -------------------------- |
| Delivery, Mobile Money, direct-to-rider                            | 5 (paid, vendor new order, courier offer, out for delivery, delivered)    | 6 (vendor accepted, vendor ready+code, vendor "rider on the way", rider instructions, rider picked up, rider delivered) | **$0.044**                 |
| Delivery, Mobile Money, company dispatcher (default for companies) | 6 (adds `courier_job_assigned` to the rider after the dispatcher accepts) | 6                                                                                                                       | **$0.048**                 |
| Delivery, cash on delivery, direct-to-rider                        | 6.3 (adds COD confirm and 0.3 remittance reminders)                       | 7 (adds the cash Flow reply)                                                                                            | **$0.053**                 |
| Delivery, cash on delivery, company dispatcher                     | 7.3                                                                       | 7                                                                                                                       | **$0.057**                 |
| Pickup, Mobile Money                                               | 3                                                                         | 2                                                                                                                       | **$0.020**                 |
| Event ticket                                                       | 2.1                                                                       | 0                                                                                                                       | **$0.008**                 |
| Service booking (RFQ)                                              | 6                                                                         | 2                                                                                                                       | **$0.032**                 |
| Failure path add-on (about 8% of orders)                           | +3                                                                        | +1                                                                                                                      | +$0.016 per affected order |

Assumed mix: 50% delivery Mobile Money, 15% COD delivery, 20% pickup, 10% events, 5% services; **70% of deliveries go through a company dispatcher** (the default, 30% direct-to-rider); plus 1.5 W per order for customer and vendor questions and menu use. Blended: **about 5.25 T and 6.1 W per order, about $0.046 per order** (up from the first estimate of $0.04, which omitted the dispatcher assignment template and the vendor "rider on the way" message). These blended counts are the A10 acceptance targets, and the staging walk must measure dispatcher and direct-to-rider orders separately.

### 16.2 Monthly cost

Fixed lines: vendor weekly summary (50 vendors × 4.3 = 215 T), admin digest and alerts (about 35 T): about $1.

| Orders / month | Templates   | In-window   | Billable W (minus 1,000 free) | Cost (no marketing) | At the high rate pair (+15%) | With the $15 marketing cap |
| -------------- | ----------- | ----------- | ----------------------------- | ------------------- | ---------------------------- | -------------------------- |
| **100**        | about 775   | about 610   | 0                             | **about $3**        | about $3.6                   | about $18                  |
| **1,000**      | about 5,500 | about 6,130 | about 5,130                   | **about $43**       | about $49                    | about $58                  |

Reading: the free 1,000 service messages cover almost everything at 100 orders; at 1,000 orders the cost is roughly **$0.046 per order**, so it needs to be priced into the commission or delivery fee. A naive multi-step chat design roughly doubles the in-window count.

### 16.3 Ways to cut messages

1. Merge confirmed + paid into one template; drop `order_accepted` and `order_shipped` for customers (in-app/email).
2. **Dispatcher model** (1 offer per job) instead of broadcasting offers to every rider; sequential offers capped at 3 for independents.
3. Rider and vendor replies use typed keywords (`PICKUP 4821`, `DELIVERED 482913`), so no Flow launch per job.
4. Batch quote notifications (one per RFQ per 30 minutes) and one daily event digest per organiser.
5. Reuse an open window: if a person messaged in the last 24h, the API sends the next update as one combined W instead of a new T (a combined message, not extra free messages).
6. Weekly summaries and review requests default to email unless opted in to WhatsApp.
7. Click-to-WhatsApp entry (free 7-day entry window) for vendor recruitment.
8. Unknown senders get a daily bot-reply budget; per-phone rate limits.

### 16.4 Budget cap and alert

Three nested limits, all in `platform_config`, enforced by the atomic reservation described in 5.4:

- **Marketing cap** $15/month (hard stop for marketing only).
- **Total WhatsApp budget** (**$60/month**, set by King on 20 Dec): alert King at **80%** (admin WhatsApp alerts and email); at 100% marketing and non-urgent utility (reminders, digests, weekly summaries) stop and fall back to email, while order-critical templates (new order, courier offer, out for delivery with code, delivered, refund) keep sending until the **emergency cap** (125% of budget), which pages ops and falls back to email for everything.
- **Daily burn alert**: more than 3× the trailing 7-day daily average triggers an ops alert (loop or abuse detection).
