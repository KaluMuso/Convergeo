import { readFileSync } from "node:fs";
import { join } from "node:path";

import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { CartEmptyTrustList } from "./cart-empty-trust-list";
import { CartPageSkeleton } from "./cart-page-skeleton";

const labels = {
  escrow: "Held by Convergeo until you confirm",
  delivery: "Delivery in Lusaka",
  pickup: "Pick up from the seller where they offer it.",
};

describe("cart first paint trust list", () => {
  it("renders on the server (no client boundary)", () => {
    const source = readFileSync(join(__dirname, "cart-empty-trust-list.tsx"), "utf8");
    expect(source).not.toMatch(/^["']use client["']/m);
    const html = renderToString(<CartEmptyTrustList labels={labels} />);
    expect(html).toContain(labels.escrow);
    expect(html).toContain(labels.delivery);
    expect(html).toContain(labels.pickup);
  });

  it("skeleton renders the trust slot, and omits it when not given", () => {
    const withTrust = renderToString(
      <CartPageSkeleton omitTitle trust={<CartEmptyTrustList labels={labels} />} />,
    );
    expect(withTrust).toContain("cart-empty-trust-list");
    expect(withTrust).toContain(labels.escrow);
    expect(renderToString(<CartPageSkeleton omitTitle />)).not.toContain("cart-empty-trust-list");
  });
});
