// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import marketing from "../../../../../../../packages/i18n/messages/en/marketing.json";

vi.mock("../../../../../lib/api-base-url", () => ({
  getApiBaseUrl: () => "http://localhost:8000",
}));

import { BetaGate } from "./beta-gate";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function renderGate() {
  return render(
    <NextIntlClientProvider locale="en" messages={{ marketing }}>
      <BetaGate locale="en" />
    </NextIntlClientProvider>,
  );
}

describe("BetaGate (public_launch flag ON)", () => {
  it("shows success when redeem returns public access", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({ outcome: "public", granted: true }),
      }),
    );
    renderGate();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "unused" } });
    fireEvent.click(screen.getByRole("button", { name: marketing.beta.form.submit }));
    await waitFor(() =>
      expect(screen.getByText(marketing.beta.success.heading)).toBeInTheDocument(),
    );
  });
});
