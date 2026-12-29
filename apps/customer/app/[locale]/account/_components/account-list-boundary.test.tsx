import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ refresh: vi.fn() }),
}));

const sessionState = {
  session: { user: { id: "acct-1" } } as { user: { id: string } } | null,
  loading: false,
  generation: 1,
};

vi.mock("../../../../lib/customer-session", () => ({
  useSession: () => sessionState,
}));

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string) => key,
}));

import { AccountListBoundary } from "./account-list-boundary";

describe("AccountListBoundary", () => {
  it("shows a sync loading shell when the browser identity does not match", () => {
    sessionState.session = { user: { id: "other-user" } };
    render(
      <AccountListBoundary accountId="acct-1">
        <p>Server list</p>
      </AccountListBoundary>,
    );
    expect(screen.getByTestId("account-list-sync-loading")).toBeTruthy();
    expect(screen.queryByText("Server list")).toBeNull();
    sessionState.session = { user: { id: "acct-1" } };
  });
});
