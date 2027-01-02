// @vitest-environment jsdom
import { ApiError } from "@vergeo/config";
import { NextIntlClientProvider } from "next-intl";
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import adminMessages from "../../../../../../packages/i18n/messages/en/admin.json";

import { WhatsAppInboundInbox } from "./WhatsAppInboundInbox";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const request = vi.hoisted(() => vi.fn());
vi.mock("../../../../lib/roles-api", () => ({ rolesApi: { request } }));

const message = {
  id: "11111111-1111-4111-8111-111111111111",
  from_phone_masked: "****4567",
  body: "Plain question",
  status: "open",
  received_at: "2026-12-19T20:00:00+00:00",
};

const htmlBody = {
  ...message,
  body: '<a href="https://evil.test">click</a> &amp; more',
};

let root: Root | null = null;

async function show() {
  document.body.replaceChildren(document.createElement("div"));
  root = createRoot(document.body.firstElementChild as HTMLElement);
  await act(async () => {
    root?.render(
      <NextIntlClientProvider locale="en" messages={{ admin: adminMessages }}>
        <WhatsAppInboundInbox locale="en" />
      </NextIntlClientProvider>,
    );
  });
}

async function press(label: string) {
  const button = [...document.querySelectorAll("button")].find(
    (node) => node.textContent === label,
  );
  if (!button) throw new Error(`button "${label}" missing`);
  await act(async () => button.click());
}

function loadMoreControl() {
  return [...document.querySelectorAll("button")].find((node) => {
    const text = node.textContent ?? "";
    return text === "Load more" || text === "Loading more…";
  });
}

beforeEach(() => request.mockReset());
afterEach(async () => {
  await act(async () => root?.unmount());
});

describe("WhatsAppInboundInbox", () => {
  it("shows inbox off without calling mark-handled", async () => {
    request.mockResolvedValueOnce({ inbox_enabled: false, items: [], has_more: false });
    await show();
    await vi.waitFor(() =>
      expect(document.querySelector('[data-testid="whatsapp-inbound-off"]')).toBeTruthy(),
    );
    expect(document.body.textContent).toContain("The inbox is off");
    expect(request).toHaveBeenCalledTimes(1);
  });

  it("renders HTML in a message as plain text", async () => {
    request
      .mockResolvedValueOnce({ inbox_enabled: true, items: [htmlBody], has_more: false })
      .mockResolvedValueOnce({ ...htmlBody, from_phone: "****4567" });
    await show();
    await vi.waitFor(() =>
      expect(document.querySelector('[data-testid="whatsapp-inbound-body"]')).toBeTruthy(),
    );
    const body = document.querySelector('[data-testid="whatsapp-inbound-body"]');
    expect(body?.textContent).toContain('<a href="https://evil.test">click</a> &amp; more');
    expect(document.querySelector("a")).toBeNull();
  });

  it("shows an empty list state", async () => {
    request.mockResolvedValueOnce({ inbox_enabled: true, items: [], has_more: false });
    await show();
    await vi.waitFor(() =>
      expect(document.querySelector('[data-testid="whatsapp-inbound-empty"]')).toBeTruthy(),
    );
  });

  it("shows a failed list state", async () => {
    request.mockRejectedValueOnce(new ApiError("forbidden", "nope", { status: 403 }));
    await show();
    await vi.waitFor(() => expect(document.body.textContent).toContain("Only a full admin"));
  });

  it("loads more using the last visible message as cursor", async () => {
    const older = {
      ...message,
      id: "22222222-2222-4222-8222-222222222222",
      received_at: "2026-12-18T20:00:00+00:00",
    };
    request
      .mockResolvedValueOnce({ inbox_enabled: true, items: [message], has_more: true })
      .mockResolvedValueOnce({ ...message, from_phone: "****4567" })
      .mockResolvedValueOnce({ inbox_enabled: true, items: [older], has_more: false });
    await show();
    await vi.waitFor(() =>
      expect(document.querySelector('[data-testid="whatsapp-inbound-list"]')).toBeTruthy(),
    );
    await press("Load more");
    const loadMoreUrl = String(request.mock.calls[2]?.[0]);
    expect(loadMoreUrl).toContain("before_id=11111111-1111-4111-8111-111111111111");
    expect(loadMoreUrl).toContain(`before=${encodeURIComponent("2026-12-19T20:00:00+00:00")}`);
  });

  it("shows the detail phone from the server in the opened pane only", async () => {
    request
      .mockResolvedValueOnce({ inbox_enabled: true, items: [message], has_more: false })
      .mockResolvedValueOnce({ ...message, from_phone: "+260971234567" });
    await show();
    await vi.waitFor(() =>
      expect(document.querySelector('[data-testid="whatsapp-inbound-detail-phone"]')).toBeTruthy(),
    );
    const listPhone = document.querySelector('[data-testid="whatsapp-inbound-list"] .font-mono');
    const detailPhone = document.querySelector('[data-testid="whatsapp-inbound-detail-phone"]');
    expect(listPhone?.textContent).toBe("****4567");
    expect(detailPhone?.textContent).toBe("+260971234567");
  });

  it("load more after mark handled uses the last row cursor, not offset", async () => {
    const page = Array.from({ length: 50 }, (_, index) => ({
      ...message,
      id: `11111111-1111-4111-8111-${String(index).padStart(12, "0")}`,
    }));
    const lastVisible = page[49];
    if (!lastVisible) throw new Error("expected 50th page item");
    request
      .mockResolvedValueOnce({ inbox_enabled: true, items: page, has_more: true })
      .mockResolvedValueOnce({ ...page[0], from_phone: "****4567" })
      .mockResolvedValueOnce({ ...page[0], status: "resolved" })
      .mockResolvedValueOnce({ inbox_enabled: true, items: [], has_more: false });
    await show();
    await vi.waitFor(() =>
      expect(document.querySelectorAll('[data-testid="whatsapp-inbound-list"] li').length).toBe(50),
    );
    await press("Mark as handled");
    await vi.waitFor(() =>
      expect(document.querySelectorAll('[data-testid="whatsapp-inbound-list"] li').length).toBe(49),
    );
    await press("Load more");
    await vi.waitFor(() =>
      expect(
        request.mock.calls.some(
          (call) =>
            String(call[0]).includes("before_id=") && String(call[0]).includes(lastVisible.id),
        ),
      ).toBe(true),
    );
    const loadMoreUrl = String(
      request.mock.calls.find((call) => String(call[0]).includes("before_id="))?.[0],
    );
    expect(loadMoreUrl).not.toContain("offset=");
  });

  it("load more still works when every visible message was marked handled", async () => {
    request
      .mockResolvedValueOnce({ inbox_enabled: true, items: [message], has_more: true })
      .mockResolvedValueOnce({ ...message, from_phone: "****4567" })
      .mockResolvedValueOnce({ ...message, status: "resolved" })
      .mockResolvedValueOnce({
        inbox_enabled: true,
        items: [
          {
            ...message,
            id: "22222222-2222-4222-8222-222222222222",
            received_at: "2026-12-15T20:00:00+00:00",
          },
        ],
        has_more: false,
      });
    await show();
    await vi.waitFor(() =>
      expect(document.querySelectorAll('[data-testid="whatsapp-inbound-list"] li').length).toBe(1),
    );
    await press("Mark as handled");
    await vi.waitFor(() =>
      expect(document.querySelector('[data-testid="whatsapp-inbound-empty"]')).toBeTruthy(),
    );
    expect(document.body.textContent).toContain("Load more");
    await press("Load more");
    await vi.waitFor(() =>
      expect(document.querySelectorAll('[data-testid="whatsapp-inbound-list"] li').length).toBe(1),
    );
    const loadMoreUrl = String(request.mock.calls[3]?.[0]);
    expect(loadMoreUrl).toContain("before_id=11111111-1111-4111-8111-111111111111");
    expect(loadMoreUrl).toContain(`before=${encodeURIComponent("2026-12-19T20:00:00+00:00")}`);
  });

  it("ignores a stale load-more response after the filter changes", async () => {
    const handledMsg = { ...message, status: "resolved", body: "Handled only" };
    let resolveStale: (value: unknown) => void;
    const stalePromise = new Promise((resolve) => {
      resolveStale = resolve;
    });

    request
      .mockResolvedValueOnce({ inbox_enabled: true, items: [message], has_more: true })
      .mockResolvedValueOnce({ ...message, from_phone: "****4567" })
      .mockImplementationOnce(() => stalePromise)
      .mockResolvedValueOnce({ inbox_enabled: true, items: [handledMsg], has_more: false })
      .mockResolvedValueOnce({ ...handledMsg, from_phone: "****4567" });

    await show();
    await vi.waitFor(() =>
      expect(document.querySelector('[data-testid="whatsapp-inbound-list"]')).toBeTruthy(),
    );

    await press("Load more");
    await press("Handled");
    await vi.waitFor(() => expect(document.body.textContent).toContain("Handled only"));

    await act(async () => {
      resolveStale!({
        inbox_enabled: true,
        items: [{ ...message, id: "33333333-3333-4333-8333-333333333333", body: "stale open" }],
        has_more: false,
      });
      await stalePromise;
    });

    expect(document.body.textContent).toContain("Handled only");
    expect(document.body.textContent).not.toContain("stale open");
    expect(document.querySelectorAll('[data-testid="whatsapp-inbound-list"] li').length).toBe(1);
  });

  it("enables load more on the new tab after a stale load-more succeeds", async () => {
    const handledMsg = {
      ...message,
      id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
      status: "resolved",
      body: "Handled only",
    };
    const olderHandled = {
      ...handledMsg,
      id: "22222222-2222-4222-8222-222222222222",
      received_at: "2026-12-15T20:00:00+00:00",
    };
    let resolveStale: (value: unknown) => void;
    const stalePromise = new Promise((resolve) => {
      resolveStale = resolve;
    });

    request
      .mockResolvedValueOnce({ inbox_enabled: true, items: [message], has_more: true })
      .mockResolvedValueOnce({ ...message, from_phone: "****4567" })
      .mockImplementationOnce(() => stalePromise)
      .mockResolvedValueOnce({ inbox_enabled: true, items: [handledMsg], has_more: true })
      .mockResolvedValueOnce({ ...handledMsg, from_phone: "****4567" })
      .mockResolvedValueOnce({ inbox_enabled: true, items: [olderHandled], has_more: false });

    await show();
    await vi.waitFor(() =>
      expect(document.querySelector('[data-testid="whatsapp-inbound-list"]')).toBeTruthy(),
    );

    await press("Load more");
    await press("Handled");
    await vi.waitFor(() => expect(document.body.textContent).toContain("Handled only"));

    await act(async () => {
      resolveStale!({
        inbox_enabled: true,
        items: [{ ...message, id: "33333333-3333-4333-8333-333333333333", body: "stale open" }],
        has_more: false,
      });
      await stalePromise;
    });

    const loadMore = loadMoreControl();
    expect(loadMore).toBeTruthy();
    expect(loadMore?.disabled).toBe(false);
    expect(loadMore?.textContent).toBe("Load more");

    await press("Load more");
    await vi.waitFor(() =>
      expect(document.querySelectorAll('[data-testid="whatsapp-inbound-list"] li').length).toBe(2),
    );
    expect(document.body.textContent).not.toContain("stale open");
  });

  it("enables load more on the new tab after a stale load-more fails", async () => {
    const handledMsg = {
      ...message,
      id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
      status: "resolved",
      body: "Handled only",
    };
    const olderHandled = {
      ...handledMsg,
      id: "22222222-2222-4222-8222-222222222222",
      received_at: "2026-12-15T20:00:00+00:00",
    };
    let rejectStale: (reason?: unknown) => void;
    const stalePromise = new Promise((_, reject) => {
      rejectStale = reject;
    });

    request
      .mockResolvedValueOnce({ inbox_enabled: true, items: [message], has_more: true })
      .mockResolvedValueOnce({ ...message, from_phone: "****4567" })
      .mockImplementationOnce(() => stalePromise)
      .mockResolvedValueOnce({ inbox_enabled: true, items: [handledMsg], has_more: true })
      .mockResolvedValueOnce({ ...handledMsg, from_phone: "****4567" })
      .mockResolvedValueOnce({ inbox_enabled: true, items: [olderHandled], has_more: false });

    await show();
    await vi.waitFor(() =>
      expect(document.querySelector('[data-testid="whatsapp-inbound-list"]')).toBeTruthy(),
    );

    await press("Load more");
    await press("Handled");
    await vi.waitFor(() => expect(document.body.textContent).toContain("Handled only"));

    await act(async () => {
      rejectStale!(new ApiError("server", "stale failed", { status: 500 }));
      await stalePromise.catch(() => undefined);
    });

    const loadMore = loadMoreControl();
    expect(loadMore).toBeTruthy();
    expect(loadMore?.disabled).toBe(false);
    expect(loadMore?.textContent).toBe("Load more");

    await press("Load more");
    await vi.waitFor(() =>
      expect(document.querySelectorAll('[data-testid="whatsapp-inbound-list"] li').length).toBe(2),
    );
  });

  it("marks the selected open message as handled", async () => {
    request
      .mockResolvedValueOnce({ inbox_enabled: true, items: [message], has_more: false })
      .mockResolvedValueOnce({ ...message, from_phone: "****4567" })
      .mockResolvedValueOnce({ ...message, status: "resolved" });
    await show();
    await vi.waitFor(() =>
      expect(document.querySelector('[data-testid="whatsapp-inbound-detail"]')).toBeTruthy(),
    );
    await press("Mark as handled");
    expect(request.mock.calls[2]).toEqual([
      "/admin/support/whatsapp-inbox/11111111-1111-4111-8111-111111111111/mark-handled",
      { method: "POST" },
    ]);
    await vi.waitFor(() =>
      expect(document.querySelector('[data-testid="whatsapp-inbound-empty"]')).toBeTruthy(),
    );
  });
});
