# Daily social posts (n8n, inactive until King approves)

Workflow: `infra/n8n/social-daily-posts.json` (live draft id `2L1t9U8PWRFzjrkj`). Inactive.
API: `GET /internal/n8n/social/picks?count=3&exclude=<ids>` (X-Internal-Token, read-only).

## Flow

1. 18:00 Africa/Lusaka (or the "Manual dry run" trigger).
2. API returns up to 3 listings: active vendor, status active, not wholesale, in stock (tracked qty > 0
   or always available), active catalog product, a real non-demo photo, one per vendor first.
   The three demo vendors are suspended, so they can never appear. Recently posted IDs are excluded.
3. Kimi (via OpenRouter) writes only a short English hook (no Bemba/Nyanja until a native speaker
   reviews it, issue #1382). Any hook that mentions a price, percent, ZMW, kwacha, free delivery or a guarantee is discarded
   and a plain caption is used. Prices and the real "was" price and % off (only when `compare_at`
   exists) are inserted by code from the API, never by the model. No AI images: the photo is the
   vendor's own listing photo, cropped square (1080) by a Cloudinary URL transform.
4. A preview email goes to `SOCIAL_PREVIEW_EMAIL` only, with a button to an n8n form
   (Approve all / Reject all). The link is a form, so email scanners cannot approve by prefetching.
   No answer within 4 hours means nothing is posted.
5. On approve: Facebook Page photo posts, then Instagram container, 15 s wait, publish. Each call is
   non-blocking so one failure does not stop the others. A summary email to King lists what posted
   and includes the WhatsApp Channel text to paste by hand. If `SOCIAL_WAHA_CHANNEL_ENABLED=true`, the first 2 posts of the day are also sent to the Channel through the isolated WAHA session.

## n8n setup (King)

Env vars on the n8n container: `META_PAGE_ID`, `META_IG_USER_ID`, `SOCIAL_PREVIEW_EMAIL`
(optional `META_GRAPH_VERSION`, default v23.0). Credentials: "Meta System User Token" (Header Auth: Authorization = Bearer <token>),
"OpenRouter API Key" (Header Auth, same form); reuse "Vergeo5 Internal - N8N Token" and "Resend Ops Alerts".
Bind `settings.errorWorkflow` instance-locally. The caption model is set in the node
"Build Caption Requests" (`moonshotai/kimi-k2`).

## Meta requirements

Permissions: `pages_manage_posts`, `pages_read_engagement`, `pages_show_list`,
`instagram_basic`, `instagram_content_publish`, `business_management`. Token: a never-expiring
System User token in the Convergeo Meta Business, with the Page and the Instagram professional
account assigned as assets (full control). Instagram must be a Business/Creator account linked to
the Page. The WhatsApp Channel has no official API. By default the text is pasted by hand; the optional WAHA lane (D35 Amendment A, `docs/ops/waha-channel-posting.md`) is off by default.
