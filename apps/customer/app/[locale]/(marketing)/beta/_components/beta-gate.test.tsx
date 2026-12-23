// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import marketing from "../../../../../../../packages/i18n/messages/en/marketing.json";

import { BetaGate } from "./beta-gate";

vi.mock("../../../../../lib/api-base-url", () => ({
  getApiBaseUrl: () => "https://api.test",
}));

const messages = { marketing };

afterEach(cleanup);

function renderGate() {
  return render(
    <NextIntlClientProvider locale="en" messages={messages}>
      <BetaGate locale="en" />
    </NextIntlClientProvider>,
  );
}

describe("BetaGate", () => {
  it("shows a validation message when code is empty", async () => {
    renderGate();
    fireEvent.click(screen.getByRole("button", { name: marketing.beta.form.submit }));
    expect(await screen.findByText(marketing.beta.errors.empty)).toBeInTheDocument();
  });

  it("shows success after a granted redeem", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({ outcome: "redeemed", granted: true }),
      }),
    );
    renderGate();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "LUSAKA-2026" } });
    fireEvent.click(screen.getByRole("button", { name: marketing.beta.form.submit }));
    await waitFor(() => {
      expect(screen.getByText(marketing.beta.success.heading)).toBeInTheDocument();
    });
    expect(screen.getByRole("link", { name: marketing.beta.success.cta })).toHaveAttribute(
      "href",
      "/en",
    );
    vi.unstubAllGlobals();
  });
});
