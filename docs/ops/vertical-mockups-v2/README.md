# Vertical experience mockups v2–v6 (approved 2026-12-11)

Dev-only customer routes at `/[locale]/ui/vertical-mockups/v{2..6}` (gated like the UI kit preview). **Production vertical flags stay OFF** until King enables them.

## Shared style

- Black chrome panels (`--panel`) and bottom action bar
- One vendor brand colour per page (`brandThemeStyle` + `.v-brand-primary`) for CTA, avatar, selected chips
- Glass back/share over hero (`glassClass('card')`)
- White rounded sheet under hero (`VerticalMockupSheet`)
- Rounded cards (`VerticalBaseCard`), ≥44px tap targets

## Screens

| ID  | Route | Highlights                                                                                                              |
| --- | ----- | ----------------------------------------------------------------------------------------------------------------------- |
| V2  | `v2`  | Hero 1/5; seller row; variants; escrow trust panel + pilot COD guard; delivery/pickup cards; bottom variant+stock+price |
| V3  | `v3`  | Services pill; booking radio rows; date strip; slot grid (struck unavailable); no-payment panel; request booking        |
| V4  | `v4`  | Poster + date tile; tiers with ±; live QR trust copy; buy tickets bar                                                   |
| V5  | `v5`  | Verified business buyer pill; tier table + calculator; request quote + add boxes                                        |
| V6  | `v6`  | Shop-front; hours; contact/directions/quote tiles; landmark; shop online grid; visit shop                               |

Classifieds screen deferred to C3+.

## Capture

With `pnpm dev` (customer on :3000):

```bash
node docs/ops/screenshots/vertical-mockups-v2/capture.mjs
```
