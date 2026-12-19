import { describe, expect, it } from "vitest";

import notifications from "../../../packages/i18n/messages/en/notifications.json";

/** abandoned_cart flag ON: recovery email/SMS copy must be present and non-empty. */
describe("abandoned_cart_recovery copy", () => {
  it("defines marketing recovery body with checkout link placeholder", () => {
    const marketing = notifications.marketing.abandoned_cart_recovery as { body: string };
    expect(marketing.body.length).toBeGreaterThan(20);
    expect(marketing.body).toContain("{checkout_url}");
    expect(marketing.body).toMatch(/STOP/);
  });
});
