// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import vendor from "../../../../../../packages/i18n/messages/en/vendor.json";

import { DeliveryTermsCard } from "./delivery-terms-card";

import type { DeliveryTerms, DeliveryTermsClient } from "../_lib/delivery-terms-client";

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "t" }, loading: false }),
}));

afterEach(cleanup);

const BASE = {
  free_delivery_min_ngwee: 30_000,
  min_floor_ngwee: 30_000,
  zone_fees: [],
};
const OFF: DeliveryTerms = {
  ...BASE,
  free_delivery_all: false,
  free_delivery_method: "platform_courier",
};

describe("DeliveryTermsCard save buttons", () => {
  it("sends only one update when confirm yes is double-pressed", async () => {
    let resolve!: () => void;
    const update = vi.fn(
      () =>
        new Promise<DeliveryTerms>((res) => {
          resolve = () => res({ ...OFF, free_delivery_all: true });
        }),
    );
    const client = {
      get: vi.fn().mockResolvedValue(OFF),
      update,
    } as unknown as DeliveryTermsClient;
    render(
      <NextIntlClientProvider locale="en" messages={{ vendor }}>
        <DeliveryTermsCard client={client} />
      </NextIntlClientProvider>,
    );
    fireEvent.click(await screen.findByTestId("delivery-all-toggle"));
    const yes = screen.getByTestId("delivery-confirm-yes");
    fireEvent.click(yes);
    fireEvent.click(yes);
    await waitFor(() => expect(update).toHaveBeenCalledTimes(1));
    expect(yes).toHaveAttribute("aria-disabled", "true");
    expect(yes).not.toBeDisabled();
    resolve();
    await waitFor(() => expect(screen.queryByTestId("delivery-confirm")).not.toBeInTheDocument());
  });
});
