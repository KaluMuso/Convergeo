# Events poster V4 demo screenshots

360px WebP captures of `(dev)/ui/vertical-events` (flag `NEXT_PUBLIC_ENABLE_VERTICAL_EVENTS_DEMO=true`).

The poster is a 4:5 hero. Date and venue sit on a glass strip. Buy tickets uses the shared sticky action bar. The route stays off unless the demo flag is set, and the experience itself stays off unless `verticalShellV2` and `eventsLive` are both on.

Regenerate:

```bash
export NEXT_PUBLIC_ENABLE_UI_PREVIEW=true
export NEXT_PUBLIC_ENABLE_VERTICAL_EVENTS_DEMO=true
# customer dev on :3000 (see AGENTS.md)
node docs/ops/screenshots/vertical-v4-events-poster/capture.mjs
```
