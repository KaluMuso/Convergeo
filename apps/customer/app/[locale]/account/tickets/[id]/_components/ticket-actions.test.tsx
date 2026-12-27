// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import enEvents from "../../../../../../../../packages/i18n/messages/en/events.json";

import { TicketActions } from "./ticket-actions";

vi.mock("@vergeo/auth", () => ({
  createBrowserClient: () => ({
    auth: {
      getSession: async () => ({ data: { session: { access_token: "t" } } }),
    },
  }),
}));

const copy = enEvents.wallet.detail.cancel;

function serve(policy: object, result: object = {}, ok = true) {
  const fetchMock = vi.fn(async (_url: string, init?: RequestInit) =>
    init?.method === "POST"
      ? { ok, json: async () => result }
      : { ok: true, json: async () => policy },
  );
  vi.stubGlobal("fetch", fetchMock);
  render(
    <NextIntlClientProvider locale="en" messages={{ events: enEvents }}>
      <TicketActions ticketId="ticket" status="issued" />
    </NextIntlClientProvider>,
  );
  return () => fetchMock.mock.calls.filter(([, init]) => init?.method === "POST").length;
}

const FREE = {
  band: "none",
  refund_ngwee: 0,
  cancellable: true,
  is_free: true,
  reschedule_opt_out_open: false,
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("TicketActions", () => {
  it("cancels a free place only after asking, and never mentions a refund", async () => {
    const posts = serve(FREE, { refund_ngwee: 0, queued: false });
    fireEvent.click(await screen.findByRole("button", { name: copy.freeCta }));
    expect(screen.getByText(copy.confirmFree)).toBeInTheDocument();
    expect(posts()).toBe(0);
    expect(document.body.textContent).not.toMatch(/refund/i);

    fireEvent.click(screen.getByRole("button", { name: copy.confirmYes }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(copy.freeDone));
    expect(posts()).toBe(1);
  });

  it("lets the holder change their mind", async () => {
    const posts = serve(FREE);
    fireEvent.click(await screen.findByRole("button", { name: copy.freeCta }));
    fireEvent.click(screen.getByRole("button", { name: copy.confirmNo }));
    expect(screen.getByRole("button", { name: copy.freeCta })).toBeInTheDocument();
    expect(posts()).toBe(0);
  });

  it("says how much comes back before cancelling a paid ticket", async () => {
    serve({ ...FREE, is_free: false, band: "full", refund_ngwee: 9500 });
    fireEvent.click(await screen.findByRole("button", { name: copy.cta }));
    expect(screen.getByRole("group")).toHaveTextContent("K95.00");
  });

  it("explains when it is too late", async () => {
    serve({ ...FREE, cancellable: false });
    expect(await screen.findByText(copy.freeTooLate)).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("says so when cancelling fails", async () => {
    serve(FREE, { error: { code: "internal_error" } }, false);
    fireEvent.click(await screen.findByRole("button", { name: copy.freeCta }));
    fireEvent.click(screen.getByRole("button", { name: copy.confirmYes }));
    expect(await screen.findByRole("alert")).toHaveTextContent(copy.failed);
  });
});
