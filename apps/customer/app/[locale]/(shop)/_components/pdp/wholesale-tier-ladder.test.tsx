import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("next-intl", () => ({
  useTranslations: () => {
    const t = (key: string) => key;
    t.raw = (key: string) => key;
    return t;
  },
}));

import { WholesaleTierLadder } from "./wholesale-tier-ladder";

describe("WholesaleTierLadder", () => {
  it("renders nothing for guests", () => {
    render(
      <WholesaleTierLadder
        basePriceNgwee={5_000}
        tiers={[{ min_qty: 10, price_ngwee: 4_000 }]}
        wholesaleEligible={false}
      />,
    );
    expect(screen.queryByTestId("tier-price-ladder")).toBeNull();
  });

  it("renders tier steps for eligible buyers", () => {
    render(
      <WholesaleTierLadder
        basePriceNgwee={5_000}
        tiers={[
          { min_qty: 10, price_ngwee: 4_000 },
          { min_qty: 50, price_ngwee: 3_500 },
        ]}
        wholesaleEligible
      />,
    );
    expect(screen.getByTestId("tier-price-ladder")).not.toBeNull();
    expect(screen.getAllByTestId("tier-price-step")).toHaveLength(3);
  });
});
