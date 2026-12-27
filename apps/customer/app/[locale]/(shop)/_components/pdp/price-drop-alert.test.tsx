// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import catalog from "../../../../../../../packages/i18n/messages/en/catalog.json";
import { subscribePriceDrop } from "../../../../../lib/engagement-api";

import { PriceDropAlert } from "./price-drop-alert";

vi.mock("../../../../../lib/engagement-api", () => ({ subscribePriceDrop: vi.fn() }));

const copy = catalog.pdp.value.priceDrop;

function subscribe(result: "ok" | "needs_offers" | "saved") {
  vi.mocked(subscribePriceDrop).mockResolvedValue(result);
  render(
    <NextIntlClientProvider locale="en" messages={{ catalog }}>
      <PriceDropAlert listingId="l1" locale="en" currentPriceNgwee={50_000} />
    </NextIntlClientProvider>,
  );
  fireEvent.click(screen.getByTestId("pdp-price-drop-subscribe"));
}

describe("PriceDropAlert", () => {
  afterEach(cleanup);

  it("promises a notice only when the settings allow the email", async () => {
    subscribe("ok");
    expect(await screen.findByText(copy.subscribed)).toBeTruthy();
    expect(screen.queryByTestId("price-drop-settings-link")).toBeNull();
  });

  it("says Send me offers is needed and links to the setting", async () => {
    subscribe("needs_offers");
    expect(await screen.findByText(copy.needsOffers)).toBeTruthy();
    expect(screen.queryByText(copy.subscribed)).toBeNull();
    expect(screen.getByTestId("price-drop-settings-link").getAttribute("href")).toBe(
      "/en/account/preferences",
    );
  });

  it("only says the alert is saved when nothing is known about email", async () => {
    subscribe("saved");
    expect(await screen.findByText(copy.saved)).toBeTruthy();
    expect(screen.queryByText(copy.subscribed)).toBeNull();
    expect(screen.queryByTestId("price-drop-settings-link")).toBeNull();
  });
});
