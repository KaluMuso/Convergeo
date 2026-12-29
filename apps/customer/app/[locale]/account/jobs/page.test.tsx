import React from "react";
import { describe, expect, it, vi } from "vitest";

import services from "../../../../../../packages/i18n/messages/en/services.json";

vi.mock("../../../../lib/api-base-url", () => ({
  getApiBaseUrl: () => "https://api.example.test",
}));

vi.mock("../_components/account-list-server", () => ({
  getAccountListSession: vi.fn().mockResolvedValue({
    accountId: "acct-1",
    accessToken: "token",
  }),
}));

vi.mock("../_components/account-list-boundary", () => ({
  AccountListBoundary: ({ children }: { children: React.ReactNode }) => children,
}));

vi.mock("next-intl/server", () => ({
  getMessages: vi.fn().mockResolvedValue({}),
  setRequestLocale: vi.fn(),
  getRequestConfig: (config: unknown) => config,
}));

vi.mock("@vergeo/i18n", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@vergeo/i18n")>();
  return {
    ...actual,
    loadNamespace: vi.fn().mockResolvedValue(services),
  };
});

vi.mock("next/link", () => ({
  default: ({ href, children }: { href: string; children: React.ReactNode }) => (
    <a href={href}>{children}</a>
  ),
}));

import AccountJobsPage from "./page";

const originalFetch = globalThis.fetch;

describe("account jobs page", () => {
  it("renders the empty state when the API returns no jobs", async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ items: [] }),
    }) as unknown as typeof fetch;

    const tree = await AccountJobsPage({ params: Promise.resolve({ locale: "en" }) });
    const body = JSON.stringify(tree, (_, value) => (typeof value === "string" ? value : value));
    expect(body).toContain(services.quotes.list.emptyTitle);
    expect(body).toContain("/en/services/post-job");

    globalThis.fetch = originalFetch;
  });

  it("renders a load error when the API fails", async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: false,
      status: 503,
    }) as unknown as typeof fetch;

    const tree = await AccountJobsPage({ params: Promise.resolve({ locale: "en" }) });
    const body = JSON.stringify(tree, (_, value) => (typeof value === "string" ? value : value));
    expect(body).toContain(services.quotes.list.loadFailedTitle);
    expect(body).not.toContain(services.quotes.list.emptyTitle);

    globalThis.fetch = originalFetch;
  });
});
