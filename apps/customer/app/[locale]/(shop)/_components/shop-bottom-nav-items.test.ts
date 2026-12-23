import { describe, expect, it } from "vitest";

import { buildShopBottomNavItems } from "./shop-bottom-nav-items";

const labels = {
  home: "Home",
  browse: "Browse",
  ask: "Ask",
  orders: "Orders",
  account: "Account",
};

describe("buildShopBottomNavItems", () => {
  it("includes the Ask tab when ask_vergeo is on", () => {
    const items = buildShopBottomNavItems({ locale: "en", labels, askVergeo: true });
    expect(items.map((item) => item.key)).toEqual(["home", "browse", "ask", "orders", "account"]);
    expect(items.find((item) => item.key === "ask")?.href).toBe("/en/ask");
  });

  it("omits the Ask tab when ask_vergeo is off (e.g. /deals with pilot Ask disabled)", () => {
    const items = buildShopBottomNavItems({ locale: "en", labels, askVergeo: false });
    expect(items.map((item) => item.key)).toEqual(["home", "browse", "orders", "account"]);
    expect(items.some((item) => item.href.endsWith("/ask"))).toBe(false);
  });
});
