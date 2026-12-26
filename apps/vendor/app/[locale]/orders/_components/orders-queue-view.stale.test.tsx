import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@vergeo/config";
import { afterEach, describe, expect, it, vi } from "vitest";

const failure = vi.hoisted(() => ({ error: null as unknown }));

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "token" }, loading: false }),
}));
vi.mock("@vergeo/ui/src/use-visible-polling", () => ({ useVisiblePolling: vi.fn() }));
vi.mock("./orders-queue-client", () => ({
  createOrdersQueueClient: () => ({
    getDashboard: vi.fn(async () => {
      throw failure.error;
    }),
    listQueue: vi.fn(async () => []),
  }),
  readQueueCache: () => ({ saved_at: "2026-12-26T08:00:00Z", dashboard: null, queue: [] }),
  writeQueueCache: vi.fn(),
}));
vi.mock("./order-guidance", () => ({
  useDispatchCutoff: () => null,
  DispatchCutoffBanner: () => null,
  OrderNextStepHint: () => null,
}));
vi.mock("next-intl", () => ({
  useTranslations: (ns?: string) => (key: string) => (ns ? `${ns}.${key}` : key),
}));
vi.mock("next/link", () => ({
  default: ({ children }: { children: React.ReactNode }) => <a>{children}</a>,
}));

import { OrdersQueueView } from "./orders-queue-view";

afterEach(cleanup);

describe("OrdersQueueView saved copy notice", () => {
  it("says there is no internet only when the request never reached the server", async () => {
    failure.error = new ApiError("network_error", "x", { status: 0 });
    render(<OrdersQueueView locale="en" />);
    await waitFor(() => expect(screen.getByText("vendor.queue.offlineNotice")).toBeTruthy());
    expect(screen.queryByText("vendor.queue.staleNotice")).toBeNull();
  });

  it("does not blame the internet when the server refused or failed", async () => {
    failure.error = new ApiError("internal_error", "x", { status: 500 });
    render(<OrdersQueueView locale="en" />);
    await waitFor(() => expect(screen.getByText("vendor.queue.staleNotice")).toBeTruthy());
    expect(screen.queryByText("vendor.queue.offlineNotice")).toBeNull();
  });

  it("does not blame the internet for a reply the page could not read", async () => {
    failure.error = new TypeError("cannot read the reply");
    render(<OrdersQueueView locale="en" />);
    await waitFor(() => expect(screen.getByText("vendor.queue.staleNotice")).toBeTruthy());
  });
});
