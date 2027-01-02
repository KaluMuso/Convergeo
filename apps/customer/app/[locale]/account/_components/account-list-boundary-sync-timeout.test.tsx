// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import accountMessages from "../../../../../../packages/i18n/messages/en/account.json";

const refresh = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ refresh }),
}));

const sessionState = {
  session: { user: { id: "other-user" } } as { user: { id: string } } | null,
  loading: false,
  generation: 1,
};

vi.mock("../../../../lib/customer-session", () => ({
  useSession: () => sessionState,
}));

vi.mock("next-intl", () => ({
  useTranslations: (namespace: string) => (key: string) => {
    if (namespace === "account.listStates") {
      return accountMessages.listStates[key as keyof typeof accountMessages.listStates];
    }
    return key;
  },
}));

import { ACCOUNT_LIST_SYNC_TIMEOUT_MS, AccountListBoundary } from "./account-list-boundary";

describe("AccountListBoundary sync timeout", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    refresh.mockReset();
    sessionState.session = { user: { id: "other-user" } };
    sessionState.loading = false;
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    sessionState.session = { user: { id: "acct-1" } };
  });

  it("shows Try again when account sync loading does not resolve", () => {
    render(
      <AccountListBoundary accountId="acct-1">
        <p>Server orders list</p>
      </AccountListBoundary>,
    );

    expect(screen.getByTestId("account-list-sync-loading")).toBeInTheDocument();
    expect(screen.queryByText("Server orders list")).not.toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(ACCOUNT_LIST_SYNC_TIMEOUT_MS);
    });

    expect(screen.getByTestId("account-list-sync-error")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: accountMessages.listStates.retry }),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("account-list-sync-loading")).not.toBeInTheDocument();
  });

  it("restarts the sync timeout on each Try again", () => {
    render(
      <AccountListBoundary accountId="acct-1">
        <p>Server orders list</p>
      </AccountListBoundary>,
    );

    for (let attempt = 0; attempt < 2; attempt += 1) {
      act(() => {
        vi.advanceTimersByTime(ACCOUNT_LIST_SYNC_TIMEOUT_MS);
      });

      expect(screen.getByTestId("account-list-sync-error")).toBeInTheDocument();

      const refreshCallsBeforeRetry = refresh.mock.calls.length;
      fireEvent.click(screen.getByRole("button", { name: accountMessages.listStates.retry }));
      expect(refresh.mock.calls.length).toBe(refreshCallsBeforeRetry + 1);
      expect(screen.getByTestId("account-list-sync-loading")).toBeInTheDocument();
      expect(screen.queryByTestId("account-list-sync-error")).not.toBeInTheDocument();

      act(() => {
        vi.advanceTimersByTime(ACCOUNT_LIST_SYNC_TIMEOUT_MS - 1);
      });
      expect(screen.getByTestId("account-list-sync-loading")).toBeInTheDocument();

      act(() => {
        vi.advanceTimersByTime(1);
      });
    }

    expect(screen.getByTestId("account-list-sync-error")).toBeInTheDocument();
  });
});
