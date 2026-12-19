# M17 — Customer clips (spec)

**Status:** spec, 10 Dec 2026. **Flag:** `clips_customer` (default OFF). **Go-live:** after the 18 Dec pilot, King flips it.
**Decided by King (10 Dec 23:30).** Builds on vendor Clips (`docs/plan/m17-video-feed.md`, `docs/ops/clip-moderation-policy.md`, `docs/ops/clip-cost-runbook.md`). Where this spec is silent, the vendor-clips rule applies.

## 1. What it is, and is not

A signed-in shopper uploads a short clip (a "how it looks in real life" video) that appears in a customer clips feed after an admin approves it.
It is **not** shoppable: no links to products, services or events, no price, no add-to-cart, **comments off**. Nothing about it touches money, orders or payouts.

## 2. Decision: separate tables, not `video_clips`

`video_clips.vendor_id` is NOT NULL and its RLS, ranking, attribution, strike rule and quota are all vendor-shaped. Bolting customers on would need a nullable vendor, and a public `published` customer clip could then leak into vendor feeds, ranking and attribution. So:

- `customer_clips` (own table, own RLS, own state machine, own feed endpoint). Nothing in the vendor-clips queries changes.
- Reuse (not fork): Cloudinary signing (`build_signed_clip_params`), screen.py caption screen, the transcode webhook (routed by folder, see §6), `audit_log`.

## 3. Eligibility (all checked server-side on every create; fail closed)

1. Signed in.
2. Phone verified: `auth.users.phone_confirmed_at` set (use `services/identity.py`).
3. Account age >= 7 days (`auth.users.created_at`).
4. 18+ confirmation and clip-guidelines acceptance, stored in `customer_clip_consents` (user_id, adult_confirmed_at, guidelines_version, accepted_at). Re-prompt when `guidelines_version` changes. No date of birth collected.
5. Not suspended from clips (see §8 strikes).
6. Flag `clips_customer` on **and** master `clips` flag on (customer clips never run when clips is killed).
   Every failure returns a distinct, i18n-keyed error code so the UI can say what is missing.

## 4. Limits

- Duration <= 30 s (DB CHECK and Cloudinary `duration` param). Size <= 30 MB (signed `max_file_size`). Formats mp4/mov/webm.
- 2 clips per rolling 7 days per user, counting draft/screening/pending/published (not rejected). Counted in the create endpoint under a row lock on the user's consent row, so concurrent creates cannot both pass.
- Rate limit on create and report endpoints through the registered policy table.

## 5. Lifecycle (guarded functions only, audit_log row per transition)

`draft -> screening -> pending -> published | rejected`; `published -> taken_down`. `rejected`/`taken_down` terminal. Customer clips use `pending` (not `pending_review`) only as a status name inside `customer_clips`.

- Caption (optional, <= 150 chars) is screened with screen.py **before** an upload slot is issued.
- The automated screen may only reject. Nothing publishes without `POST /admin/customer-clips/{id}/approve`. Approval refused (422) when renditions/poster/duration are missing, as vendor clips.
- Reject and takedown require a reason, shown to the author.

## 6. Upload and transcode

Signed direct upload to folder `customer-clips/` (with the `CLOUDINARY_FOLDER_PREFIX`, so staging stays under `staging/`). **EXIF/GPS stripped:** the upload signing params set strip of metadata on the stored original and on every eager rendition (Cloudinary `fl_strip_profile` / metadata removal on eager transformations; verify on staging with `exiftool` on the delivered file, which is a required test step). The transcode webhook routes on the `customer-clips/` folder to `customer_clips`; a vendor clip webhook never touches this table and vice versa (test both directions).

## 7. Cost guard (separate from vendor)

- New table `customer_clip_spend_monthly` (clone of `clip_spend_monthly`, integer micro-USD) and `customer_clip_record_spend()` SECURITY DEFINER, service_role only. Cap key `clip_customer_monthly_cap_usd`, default **3**, in `platform_config`.
- Tripping it pauses **customer uploads only** (kill switch `killed_at`, reset recorded by `admin_reset_at`, same as vendor). It must not read or write `clip_spend_monthly`; the vendor guard must not read the customer one. Test both: customer overspend leaves vendor uploads open and the reverse.
- Admin cost panel gets a second row for customer spend.

## 8. Moderation, reports, takedown

- Admin **Clips -> Customer queue** (new tab next to the vendor queue): list `pending`, play, approve / reject(reason). Every action writes `audit_log`.
- Report button on every public customer clip (deduped by `(clip_id, reporter_id)`), reports queue with the 24 h triage SLO flag (reuse `ClipReportsQueue` pattern). Uphold = instant takedown. Takedown within <= 24 h SLO is shown as age badge in the queue.
- Strikes: 3 upheld takedowns in 90 days sets `clips_suspended_until` for the customer's clip right (not the account). Same trailing-window rule as vendors.
- Instant hide: public RLS matches `status = 'published'` only.

## 9. Data model (one additive migration; name must avoid auth/api/key/token/secret)

Suggested file: `YYYYMMDDHHMMSS_customer_clips.sql` (timestamp at merge, later than master and prod). Tables: `customer_clip_consents`, `customer_clips`, `customer_clip_reports`, `customer_clip_spend_monthly`; flag row `clips_customer` (false) in `feature_flags`; config row `clip_customer_monthly_cap_usd` = 3 in `platform_config`. FORCE RLS on all.
RLS:

- `customer_clips`: owner may SELECT own rows (any status) and has **no** direct INSERT/UPDATE/DELETE grant (writes go through the API with service role and guarded functions; a draft delete is an API call). Public/anon SELECT `status='published'` only. Admin SELECT all. Counters and status have no client UPDATE.
- `customer_clip_reports`: reporter inserts own row via API; admin reads; no public read.
- `customer_clip_consents`: owner reads own; writes via API only.
- `customer_clip_spend_monthly`: admin read; no client writes.
  Reversible: drop the four tables, delete two config rows. After merging, run the migration pin bump ritual (memory: migration-pin-bump-ritual) and put the file on King's push list (staging, then prod).

## 10. API

Customer: `GET /customer-clips/eligibility`, `POST /customer-clips/consent`, `POST /customer-clips` (create + signed params), `GET /customer-clips/mine`, `DELETE /customer-clips/{id}` (own draft/pending only), `GET /customer-clips` (public approved feed, keyset pagination), `POST /customer-clips/{id}/report`.
Admin: `GET /admin/customer-clips?status=`, `POST .../{id}/approve|reject|takedown`, `GET /admin/customer-clips/reports`, `POST /admin/customer-clips/reports/{id}/dismiss|uphold`.
Every mutating endpoint: authz + Pydantic strict + rate limit. Feed/endpoint 404 (not 403) when the flag is off, so the surface is invisible.

## 11. UI (apps/customer, apps/admin) — all copy via next-intl keys

- Customer: "Share a clip" entry (only when flag on): eligibility checklist screen, 18+ and guidelines consent, upload with progress, "Submitted for review" state, "My clips" list with status and rejection reason, delete, report button in the viewer, customer clips feed. Poster-first, 480p, data-saver, no autoplay with audio, as vendor clips. No price, link or cart on any of it.
- Admin: Customer queue + reports + cost row.
- English keys only; **no Bemba/Nyanja text invented** (empty keys fall back; flag for the native review in #1382).
- Glassy token rule (packages/ui): glass for the viewer overlay and header, solid for forms/consent; WCAG AA; <= 200 ms motion; reduced-transparency/motion fallbacks. Every UI PR carries 360 px light+dark before/after screenshots. JS budget <= 150 KB gz on customer routes (lazy-load the uploader).

## 12. Tests (failure paths first)

API: each eligibility failure (no phone, 6-day-old account, no consent, stale guidelines version, flag off, master `clips` off, suspended); weekly limit (2nd ok, 3rd 429) including concurrent creates; >30 s / >30 MB rejected in params; caption screen rejects before slot; state machine allow-map and conflict 409; approve refused without renditions; takedown instant (feed read excludes it); report dedupe; strikes; **cost guard separation both directions** and cap default 3; webhook routing by folder both directions; no link/price/cart fields exist in any response model (schema test); authz: customer cannot read another's drafts or call admin endpoints.
DB/RLS: anon sees published only; owner sees own all statuses, not others'; no client write grants; counters not client-updatable; added to the RLS isolation matrix.
Web: component tests for the eligibility states, consent, limit message, report flow; i18n lint clean; axe on new screens.
Staging: `exiftool` shows no GPS/EXIF on a delivered file; add to the staging clips test (thread "Test clips end to end on staging").

## 13. Rollout

Merge dark (flag off, no entry point). Migration on King's push list. Staging flag on for the clips test only. Prod: King flips `clips_customer` after the pilot; confirm `clip_customer_monthly_cap_usd` first. Kill switch: flip the flag off (instant), or trip the customer cost guard (uploads only).

## 14. PR slices

1. Migration + RLS + flag/config rows + pin bump + RLS matrix (migration lane, King's push list).
2. API: eligibility, consent, create/signing, limits, state machine, feed, report, cost guard, webhook routing, tests.
3. Admin UI: customer queue, reports, cost row.
4. Customer UI: share flow, my clips, feed, report.
   Slices 3 and 4 are Cursor lanes after 2 lands; 1 and 2 are Sonnet.
