import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import events from "../../../../../../packages/i18n/messages/en/events.json";

vi.mock("../_components/account-server", () => ({ getAccountAccessToken: async () => "token" }));
vi.mock("../../../../lib/api-base-url", () => ({ getApiBaseUrl: () => "http://wallet.test" }));
vi.mock("next-intl/server", () => ({ getMessages: async () => ({}), setRequestLocale: vi.fn() }));
vi.mock("@vergeo/i18n", () => ({ LOCALES: ["en"], loadNamespace: async () => events }));
vi.mock("./_components/claim-banner", () => ({ TicketTransferClaimBanner: () => null }));

import Page from "./page";

const request = vi.fn();
const show = async () => render(await Page({ params: Promise.resolve({ locale: "en" }) }));

beforeEach(() => vi.stubGlobal("fetch", request));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  request.mockReset();
});

describe("my tickets", () => {
  it.each([
    ["the server fails", () => request.mockResolvedValue({ ok: false })],
    ["the connection drops", () => request.mockRejectedValue(new TypeError("network"))],
  ])("does not say there are no tickets when %s", async (_name, arrange) => {
    arrange();
    await show();
    expect(screen.getByRole("alert").textContent).toContain(events.wallet.loadFailedTitle);
    expect(screen.queryByText(events.wallet.emptyTitle)).toBeNull();
  });

  it("says so when there really are none", async () => {
    request.mockResolvedValue({ ok: true, json: async () => ({ tickets: [] }) });
    await show();
    expect(screen.getByText(events.wallet.emptyTitle)).toBeTruthy();
  });

  it("shows the start in Lusaka time", async () => {
    const ticket = {
      id: "t",
      status: "issued",
      event: { id: "e", title: "Jazz", venue: null, slug: "jazz" },
      instance: { id: "i", starts_at: "2027-01-01T16:00:00Z" },
      ticket_type: { id: "y", name: "Entry", kind: "fixed" },
    };
    request.mockResolvedValue({ ok: true, json: async () => ({ tickets: [ticket] }) });
    const { container } = await show();
    expect(container.textContent).toMatch(/Jan 1, 2027, 6:00\sPM/);
  });
});
