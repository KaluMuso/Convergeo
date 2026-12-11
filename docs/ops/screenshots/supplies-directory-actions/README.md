# Supplies + directory actions (V5/V6)

360px WebP captures of the v2 supplies shell and shop-profile actions.

- `/en/supplies` and `/en/supplies/{listingId}` as a verified business buyer. Guests and consumers get **404** (D36). No public “Request bulk price”.
- Tier table and bulk calculator are glass cards (`glassClass('card')`). The calculator renders only when storefront `supplies_calculator` is true (not `supplies_calculator_enabled`).
- When `vertical_shell_v2` is on, the supplies shell uses black chrome (`data-chrome="black"`).
- `/en/v/{slug}` header: Call (`tel:` from the shop WhatsApp number), geo directions, hidden web-maps fallback, copy landmark, and the open-now chip.

Regenerate with the customer app pointed at the screenshot harness (see `capture.mjs`).
