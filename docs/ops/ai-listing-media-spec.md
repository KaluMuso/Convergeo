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
- New cap for Cloudinary credits: `platform_config.ai_media_monthly_cloudinary_credits` (default 3 of the
  25 free credits shared with image delivery). Each Cloudinary AI call adds its estimated credits to
  `ai_media_cloudinary_usage_monthly`; at the cap the call is refused (503, nothing spent).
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

Order of magnitude for 100 shops x 5 photos: bg removal 500 x 0.075 = 37.5 credits, which is more than the free 25.
So the credit cap, not the dollar cap, is the real limit. King decides before any flag goes on or any cap rises.

## Per feature

1. **Photo to draft listing (`ai_photo_listing`)**: `POST /vendor/ai-media/photo-listing` with an existing `cloudinary_public_id`
   the vendor owns. Server builds a signed, small (w_768) delivery URL and sends it to the vision model with a JSON-only
   prompt (name, category hint, brand, specs, options). Output sanitised; the name is then handed to the existing
   `run_suggestion` for the description. Response is a proposal only.
2. **Background removal (`ai_image_bg`)**: `POST /vendor/ai-media/background` {public_id, style: white|gradient|colour, colour?}.
   Cloudinary `e_background_removal` then `b_white` / gradient / `b_rgb`, uploaded as a new derived asset. Proposal with
   before/after URLs; Accept attaches it as an additional image (never replaces the original).
3. **Clean-up and upscale (`ai_image_enhance`)**: same shape, `e_enhance` / upscale, before/after preview.
4. **Translations (`ai_translate_listing`)**: `POST /vendor/ai-media/translate` {title, description, spec}. Returns en/fr/zh with
   `machine_translated: true` until Accept. Bemba and Nyanja are never generated; those fields stay for the shop to type.
5. **Illustrations (`ai_illustration`)**: extra image only. Label "Illustration, not the actual product" is stored with the
   asset and rendered by the customer app; Accept refuses position 1 and refuses a listing whose first image is not a real photo.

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

Notes for King's decision: (1) the planned Cloudinary credit cap for PR 2 is `ai_media_monthly_cloudinary_credits`, default 3 of the 25 free credits (coordinator OK'd the default; you still decide before any flag goes on). (2) The photo URL sent to the model is an unsigned Cloudinary delivery URL (`c_limit,w_768`); if the Cloudinary account has "strict transformations" on, add that transformation to the allowed list or the call fails.
