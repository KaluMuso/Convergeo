# WAHA WhatsApp Channel posting (D35 Amendment A)

**Status:** built into the social workflow, INACTIVE and OFF. Decision: `D35 Amendment A` in `docs/plan/00-decisions.md`.
**Scope:** outbound posts to the Convergeo WhatsApp **Channel** only. Nothing else. The founder accepts the ban risk for this SIM.

## Guardrails (enforced in `infra/n8n/social-daily-posts.json`)

- Runs only after the founder approves the daily batch (the step sits behind the approval form).
- Off unless n8n env `SOCIAL_WAHA_CHANNEL_ENABLED=true`. `WAHA_CHANNEL_ID` must end with `@newsletter`, otherwise nothing is sent (no DMs, no groups).
- At most 2 posts per day (counter in workflow static data), 20 s apart. Content is the approved caption plus the real listing photo.
- Separate WAHA container, session and API key from the vendor-intake lane and from `waha.vergeo.company`.
- Dedicated SIM only. Never the support number or the Cloud API number.

## Setup (founder; host work goes through the Merge and deploy thread)

1. Get a NEW SIM and number, put it in a spare phone with WhatsApp (not WhatsApp Business app tied to another number).
2. Merge and deploy thread starts a separate WAHA container for this session (session name e.g. `channel`), bound to localhost or behind Caddy with an API key. Any open port or firewall change comes to the founder first.
3. Open the WAHA dashboard QR page for the `channel` session and scan it on the new phone: WhatsApp > Linked devices > Link a device. Keep that phone online at least weekly.
4. On that WhatsApp account create the Channel "Convergeo" (Updates tab > + > Create channel). Get its id (`1203...@newsletter`) from WAHA `GET /api/{session}/channels`.
5. In n8n add the credential "WAHA Channel send-only" (Header Auth, `X-Api-Key`) and env vars `WAHA_CHANNEL_URL`, `WAHA_CHANNEL_SESSION`, `WAHA_CHANNEL_ID`. Leave `SOCIAL_WAHA_CHANNEL_ENABLED` unset until a dry run is approved, then set it to `true`.
6. Kill switch: unset or set `SOCIAL_WAHA_CHANNEL_ENABLED` to anything but `true`. The summary email still carries the Channel text for manual pasting.
