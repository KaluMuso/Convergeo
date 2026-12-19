// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import eventsMessages from "../../../../../../../../packages/i18n/messages/en/events.json";

const sessionState = vi.hoisted(() => ({
  session: null as { access_token: string } | null,
  loading: true,
}));

vi.mock("../../../../../../lib/customer-session", () => ({
  useSession: () => ({ session: sessionState.session, loading: sessionState.loading }),
}));

vi.mock("@vergeo/config", () => ({
  ApiError: class ApiError extends Error {
    code: string;
    constructor(code: string, message: string) {
      super(message);
      this.code = code;
    }
  },
  createApiClient: () => ({
    request: vi.fn(),
  }),
}));

import TransferTicketPage from "./page";

afterEach(() => {
  cleanup();
  sessionState.session = null;
  sessionState.loading = true;
});

describe("ticket transfer page", () => {
  it("prompts sign-in with accessible link text", async () => {
    sessionState.loading = false;
    sessionState.session = null;
    await act(async () => {
      render(
        <NextIntlClientProvider locale="en" messages={{ events: eventsMessages }}>
          <TransferTicketPage params={Promise.resolve({ locale: "en", id: "t1" })} />
        </NextIntlClientProvider>,
      );
    });
    await waitFor(() => expect(screen.getByTestId("ticket-transfer-signin")).toBeInTheDocument());
    const link = screen.getByRole("link", { name: eventsMessages.transfer.loginRequired });
    expect(link).toHaveAttribute("href", "/en/login");
    expect(link.className).toMatch(/min-h-11/);
  });
});
