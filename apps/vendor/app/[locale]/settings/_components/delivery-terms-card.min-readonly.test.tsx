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

describe("DeliveryTermsCard minimum input while saving", () => {
  it("sets the minimum input readOnly while a save is in flight", async () => {
    let resolve!: () => void;
    const update = vi.fn(
      () =>
        new Promise<DeliveryTerms>((res) => {
          resolve = () => res({ ...OFF, free_delivery_min_ngwee: 50_000 });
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
    const min = await screen.findByTestId("delivery-min-input");
    fireEvent.change(min, { target: { value: "500.00" } });
    fireEvent.click(screen.getByTestId("delivery-min-save"));
    await waitFor(() => expect(min).toHaveAttribute("readonly"));
    expect(min).not.toBeDisabled();
    resolve();
    await waitFor(() => expect(min).not.toHaveAttribute("readonly"));
  });
});
