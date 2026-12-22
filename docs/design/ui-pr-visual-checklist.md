# UI PR visual checklist (Duet visual check before merge)

King's rule (16 Dec 2026): every UI PR attaches **360px and desktop (1280px) screenshots, in light and dark**. Duet checks them against this list before merge. Tokens: `packages/ui` (glassy token set); no ad-hoc colours or spacing.

## Screenshots present

- [ ] 360px light, 360px dark, desktop light, desktop dark (before/after when an existing screen changes).
- [ ] Real or realistic data: long names, Bemba/Nyanja strings, missing image, empty and error states where relevant.

## Layout

- [ ] No horizontal scroll at 360px (page width equals viewport).
- [ ] Nothing clipped or cut mid-word; long text wraps (max 2 lines for chips) or truncates with the full text available elsewhere.
- [ ] Touch targets at least 44px; spacing from tokens.
- [ ] Fixed bars (header, bottom nav, chat button) do not cover content or buttons.

## Images and logos

- [ ] Logos and product photos are never cropped: fit inside, padded, neutral token background; wide logos (aspect over 1.5) in a rounded rectangle, others in a circle; initials fallback when no logo.
- [ ] Covers fill with a centre safe zone; no layout shift while loading.

## Colour and theme

- [ ] Light and dark both readable; WCAG AA contrast for text and controls.
- [ ] Glass only on header, nav, drawers, modals, lightbox, hero overlays, status strips; solid for forms, checkout fields, prices, totals, tables. At most 2-3 blur layers, none on long lists.
- [ ] Reduced-motion and reduced-transparency fallbacks; motion 200ms or less.

## Content and states

- [ ] All text from i18n keys (no hardcoded strings); ZMW via `formatK()`.
- [ ] Form controls show their selected value (for example, a select never shows a blank or "(10)" label).
- [ ] Flag-off behaviour: with the feature flag off, nothing of it is visible.

## Budget

- [ ] No new heavy JS on customer routes (150KB gz budget); images use srcset and lazy loading.
