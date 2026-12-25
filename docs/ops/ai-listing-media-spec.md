# AI listing media: spec (five features, all behind flags, default OFF)

Status: spec for King's decision. Nothing here is switched on. Pilot fixes take priority.

## Shared rules (all five)

- One flag per feature in `public.feature_flags`, seeded `false`: `ai_photo_listing`, `ai_image_bg`,
  `ai_image_enhance`, `ai_translate_listing`, `ai_illustration`. A missing row or a read error means OFF
  (same fail-closed rule as `admin_ai_assist`). With a flag off the endpoint answers 404 and the UI
  renders nothing (the flag comes from the server, never a build-time constant).
- Every feature also requires `admin_ai_assist` (the master AI switch) so King has one big off button.
- Nothing publishes. Each call stores a `proposed` row in `ai_media_suggestions`; the shop sees it, edits,
  and taps Accept or Reject. Accept writes the audit row (`status`, `decided_at`, actor) and only then
  touches the listing. Only the actor who asked can decide, once.
- Spend counts against the existing guard in `services/admin_category_ai/guard.py`:
  text calls against the text budget ($10/mo, trips its own kill switch), image calls against the image
  budget ($3/mo), and both against the overall $15/mo Ask Vergeo ceiling (D23). Per-vendor daily quota
  reuses `ai_assist_vendor_daily_text_quota` (20/day) for text; images use the platform daily image quota (5/day).
- Image processing (features 2 and 3) is NOT done with Cloudinary AI add-ons any more: see "Image processing provider plan" below
  (King, 16 Dec). The monthly cap there is in USD per provider (`ai_media_monthly_image_cap_usd`, default 0 = paid providers off),
  checked before every call; self-hosted work has no USD cost but is capped by a daily queue limit.
- Admin shows the estimated cost per use (USD and Cloudinary credits) from one table in
  `GET /admin/ai-media/costs`, so the figures on screen are the figures the guard uses.
- No invented facts or prices: all model text goes through the listing-assist sanitiser
  (`listing_ai_assist.prompts.sanitize_output` / `has_price`).
- Photos go to a vision model only after the shop taps the button; the button label and a line beside it say so.
- Derived images are new Cloudinary assets under the existing prefix rules
  (`prefixed_folder`, `assert_within_prefix`; staging stays under `staging/`). The original is never overwritten or deleted.
- Every media call is once per image: a unique (source public id, feature) row means a repeat returns the stored result at zero cost.

## Estimated cost per use

| Feature              | Provider call                                                                            | Est. AI cost (USD)           | Est. Cloudinary credits | Basis                                                                                                                 |
| -------------------- | ---------------------------------------------------------------------------------------- | ---------------------------- | ----------------------- | --------------------------------------------------------------------------------------------------------------------- |
| ai_photo_listing     | OpenRouter vision (default `openai/gpt-4o-mini`), 1 image, then the existing text assist | ~0.003 vision + ~0.0003 text | 0                       | image ~8.5k input tokens at the $0.15/M default rate in `admin_ai_model_rates`                                        |
| ai_image_bg          | Cloudinary `e_background_removal`, stored as derived upload                              | 0                            | 0.075                   | 75 transformations (1 credit = 1,000), figure checked 28 Nov in our Cloudinary note; to be re-verified in the console |
| ai_image_enhance     | Cloudinary enhance/upscale, stored                                                       | 0                            | 0.100                   | 100 transformations, same source                                                                                      |
| ai_translate_listing | OpenRouter text, EN+FR+ZH in one call                                                    | ~0.0005                      | 0                       | ~3k tokens at the text rate                                                                                           |
| ai_illustration      | Cloudinary generate-image (existing `generate_image_options`)                            | ~0.04 (existing image unit)  | unmeasured              | text-to-image cost has never been measured; first test run will record it in `admin_ai_cost_log` before King decides  |

Why the provider plan changed: 100 shops x 5 photos = 500 background removals x 0.075 credit = 37.5 Cloudinary credits, more than the free 25,
which would force the $99 Plus plan and break the $50/month ceiling. King decides before any flag goes on or any cap rises.

## Per feature

1. **Photo to draft listing (`ai_photo_listing`)**: `POST /vendor/ai-media/photo-listing` with an existing `cloudinary_public_id`
   the vendor owns. Server builds a signed, small (w_768) delivery URL and sends it to the vision model with a JSON-only
   prompt (name, category hint, brand, specs, options). Output sanitised; the name is then handed to the existing
   `run_suggestion` for the description. Response is a proposal only.
2. **Background removal (`ai_image_bg`)**: `POST /vendor/ai-media/background` {image_id, style: white|gradient|colour, colour?}.
   Queues one job per image (second request returns the stored result). The worker (see provider plan) removes the background to a
   transparent cut-out; we composite white, the brand gradient or the chosen colour ourselves, upload the result as a new normal
   Cloudinary asset, and keep the original. Proposal with before/after; Accept attaches it as an additional image (never replaces the original).
3. **Clean-up and upscale (`ai_image_enhance`)**: same shape. Under about 800px on the long edge: AI upscale. Otherwise: cheap auto clean-up
   (brightness, sharpen, crop) with no AI. Before/after preview; once per image; original kept.
4. **Translations (`ai_translate_listing`)**: `POST /vendor/ai-media/translate` {title, description, spec}. Returns en/fr/zh with
   `machine_translated: true` until Accept. Bemba and Nyanja are never generated; those fields stay for the shop to type.
5. **Illustrations (`ai_illustration`)**: extra image only. Label "Illustration, not the actual product" is stored with the
   asset and rendered by the customer app; Accept refuses position 1 and refuses a listing whose first image is not a real photo.
   Built (PR 5): `POST /vendor/ai-media/illustration` (+ `/{suggestion_id}/accept`). The marker is the `/illustration/` folder
   in the Cloudinary public id, so no migration. Limits: 3 per shop per day, platform daily image quota, monthly kill switch.
   Needs a real photo in slot 1 and a free slot; the image takes the first free slot from 2. Names with prices, links or
   phone numbers are refused. Provider failures are logged at cost 0.
   **How to switch on** (King only, after the pilot): `insert into public.feature_flags(flag, enabled) values ('ai_illustration', true)
on conflict (flag) do update set enabled = true;` with `admin_ai_assist` already on and `CLOUDINARY_URL` set. Cost per run is
   unmeasured until the first paid test, which waits for King's yes.

## Image processing provider plan (King, 16 Dec; spec only, nothing built, flags OFF)

Order of use for features 2 and 3:

1. **Default: self-hosted worker** on the OCI leftover VM (never on the Hetzner API box). Queued, one image at a time, once per image, original kept,
   result uploaded to Cloudinary as a normal upload (storage only, no add-on credits). Marginal cost $0 (VM already paid for).
2. **Fallback: Replicate pay-per-use** when the queue is backed up or an automatic quality check fails.
3. **To evaluate: Photoroom API Basic**, sandbox test on 20 real product photos against the self-hosted result before any decision.
4. Backgrounds (white, brand gradient, chosen colour) are composited by us. No paid background add-on.
5. Upscale only when the image is under about 800px; otherwise the cheap auto clean-up.
6. Admin shows a monthly cost cap and spend per provider. King approves any paid provider before it is switched on; default cap is 0 (paid providers off).

### Licence check (commercial use)

| Component                      | Licence                  | Commercial use                          | How checked                                                                                               |
| ------------------------------ | ------------------------ | --------------------------------------- | --------------------------------------------------------------------------------------------------------- |
| rembg (code, wraps the models) | MIT                      | Yes                                     | LICENSE.txt in danielgatis/rembg read 16 Dec                                                              |
| U2-Net (default rembg model)   | Apache 2.0               | Yes                                     | LICENSE in xuebinqin/U-2-Net read 16 Dec; weights licence still to confirm in the release notes           |
| BiRefNet (code and weights)    | MIT                      | Yes                                     | LICENSE in ZhengPeng7/BiRefNet and Hugging Face model card (licence: mit) read 16 Dec                     |
| Real-ESRGAN (upscale)          | BSD 3-Clause             | Yes for the code and the x4plus weights | licence text seen in a mirror of the repo 16 Dec; read it from xinntao/Real-ESRGAN itself before building |
| **BRIA RMBG-1.4 / RMBG-2.0**   | CC BY-NC / bria-rmbg     | **No** without a paid BRIA agreement    | model card says commercial use is subject to a commercial agreement. Do not use.                          |
| Other ESRGAN-family upscalers  | some are CC-BY-NC-SA 4.0 | Often **no**                            | check each weights file; use only the BSD x4plus                                                          |
| Replicate-hosted models        | set per model            | Not checked                             | each model page must show a commercial-use licence before it is allowed in the fallback list              |
| Photoroom API                  | service terms            | Yes (paid API)                          | not read in full; confirm terms before a trial                                                            |

### Cost comparison

Prices as found 16 Dec (Replicate GPU rates and some per-run prices from replicate.com; Photoroom from its docs and third-party listings; the ~$0.02 and ~$0.03 Replicate figures are King's and were not found on a Replicate model page, so confirm them on the exact model).

| Option                                  | Cost per image                               | 500 images/month               | 2,000 images/month | Notes                                                                                                                |
| --------------------------------------- | -------------------------------------------- | ------------------------------ | ------------------ | -------------------------------------------------------------------------------------------------------------------- |
| Self-hosted rembg or BiRefNet on OCI VM | $0 marginal                                  | $0                             | $0                 | needs a CPU benchmark; BiRefNet is heavier than U2-Net. Speed on the leftover VM is unmeasured                       |
| Replicate background removal            | ~$0.02                                       | ~$10                           | ~$40               | Replicate GPU rates: T4 $0.000225/s, L40S $0.000975/s, A100 $0.0014/s                                                |
| Replicate Real-ESRGAN upscale           | ~$0.001 to $0.04 by model/GPU (King: ~$0.03) | ~$0.5 to $20                   | ~$2 to $80         | per-run figures from several Replicate Real-ESRGAN pages; choose a cheap model, check its licence                    |
| Photoroom API Basic                     | $0.02 ($20 per 1,000)                        | $20 (if billed flat per 1,000) | $40 at $0.02 each  | billing model unclear (flat plan or per call); 1,000 free sandbox images (watermarked per one source). Evaluate only |
| Cloudinary AI add-on (previous plan)    | 0.075 credit                                 | 37.5 credits                   | 150 credits        | free plan has 25 credits; the next plan is $99/month, which breaks the $50 ceiling                                   |

Compositing the background (white, gradient, colour) is plain image work in the worker, so it adds no provider cost.
Recommendation: self-hosted first, Replicate fallback capped at a low monthly USD figure, Photoroom only if the 20-photo test beats the self-hosted cut-outs.

### What is on hold

PR 2 (`ai_image_bg`) and PR 3 (`ai_image_enhance`) are on hold until King approves this plan. Nothing will be built for the OCI worker,
and no Replicate or Photoroom account will be created, before that approval.

## Delivery plan

Spec issue (this) -> one PR per feature (each: migration for its flag only if not already seeded, API, vendor UI, tests for
flag off / quota exhausted / provider failure / price scrubbed, 360px screenshots, "how to switch on" note).
Shared groundwork (`services/ai_media`, tables, cost table) ships inside PR 1 and is reused by 2-5.
Merge: not before Tue 22 Dec opening unless flag-off, green, reviewed, and Duet has confirmed nothing is visible with the flag off;
otherwise the Sat 19 wave or after the pilot.

## How to switch on (photo draft, `ai_photo_listing`)

Nothing is seeded: a missing row is OFF. When you decide (after the cost table above and the budget are agreed):

```sql
-- staging first
insert into public.feature_flags (flag, enabled) values ('ai_photo_listing', true)
on conflict (flag) do update set enabled = true;
```

It also needs the master switch `admin_ai_assist` ON and `OPENROUTER_API_KEY` in the API env (optional `AI_PHOTO_MODEL`, default `openai/gpt-4o-mini`; the model must accept images).
Check: vendor app > Add a listing > "Add a new product" shows "Fill details from a photo"; `GET /admin/ai-media/costs` lists the flag as true.
Off again: set `enabled = false`; the button disappears and the endpoint answers 404 at once. Spend shows in the admin AI cost log under action `ai_photo_listing`.
Each call counts against the $10/mo text budget and the $15/mo overall ceiling, and against the vendor's 20 calls/day.

Notes for King's decision: (1) the earlier Cloudinary credit cap idea for PR 2 is replaced by the provider plan above (USD cap per provider, default 0). (2) The photo URL sent to the model is an unsigned Cloudinary delivery URL (`c_limit,w_768`); if the Cloudinary account has "strict transformations" on, add that transformation to the allowed list or the call fails.

### Illustration guard rails (review fixes, 22 Dec)

- An illustration is never the first or only photo, enforced in the API: attach refuses illustration ids, delete refuses to leave one as slot 1, reorder refuses to put one first. Accept adds it to slot 2 or later after the listing-status and plan photo-cap checks.
- It is left out of shared canonical product photos, used-goods photo evidence and Google product data.
- The per-shop daily limit (3) reuses the registered `admin_ai_image` rate scope with an `illustration:vendor:<id>:<day>` key, so no migration is needed.
- A timeout, transport error, 5xx or a 200 without a usable id counts the estimated cost against the monthly cap. Only a 4xx refusal or a missing key counts as nothing.
