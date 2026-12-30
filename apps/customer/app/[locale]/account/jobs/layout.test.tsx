// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import accountMessages from "../../../../../../packages/i18n/messages/en/account.json";
import servicesMessages from "../../../../../../packages/i18n/messages/en/services.json";
import { AccountListBoundary } from "../_components/account-list-boundary";

import AccountJobsLayout from "./layout";

const loadNamespaceMock = vi.hoisted(() => vi.fn());

const sessionState = {
  session: { user: { id: "other-user" } } as { user: { id: string } } | null,
  loading: false,
  generation: 1,
};

vi.mock("../../../../lib/customer-session", () => ({
  useSession: () => sessionState,
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ refresh: vi.fn() }),
}));

vi.mock("next-intl/server", () => ({
  setRequestLocale: vi.fn(),
  getRequestConfig: (config: unknown) => config,
}));

vi.mock("@vergeo/i18n", () => ({
  LOCALES: ["en", "bem", "nya", "fr", "zh"],
  loadNamespace: loadNamespaceMock,
}));

loadNamespaceMock.mockImplementation(async (_locale: string, namespace: string) => {
  if (namespace === "account") return accountMessages;
  if (namespace === "services") return servicesMessages;
  return {};
});

function JobsLoadingProbe() {
  return (
    <AccountListBoundary accountId="server-account">
      <p>Server jobs list</p>
    </AccountListBoundary>
  );
}

describe("AccountJobsLayout", () => {
  it("supplies account listStates for the jobs sync loading screen reader text", async () => {
    const tree = await AccountJobsLayout({
      params: Promise.resolve({ locale: "en" }),
      children: <JobsLoadingProbe />,
    });
    render(tree);
    expect(await screen.findByText(accountMessages.listStates.refreshing)).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.queryByText("Server jobs list")).not.toBeInTheDocument();
    });
    expect(screen.queryByText("refreshing")).not.toBeInTheDocument();
  });
});
