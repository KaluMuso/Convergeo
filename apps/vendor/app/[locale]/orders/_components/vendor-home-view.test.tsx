import { cleanup, render, screen } from "@testing-library/react";
import { ApiError } from "@vergeo/config";
import { afterEach, describe, expect, it, vi } from "vitest";

const getDashboard = vi.fn();

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "token" }, loading: false }),
}));
vi.mock("../../analytics/_lib/analytics-client", () => ({
  createAnalyticsClient: () => ({ getSummary: vi.fn(async () => null) }),
}));
vi.mock("../../onboarding/_lib/kyc-client", () => ({
  createKycClient: () => ({ getApplication: vi.fn(async () => null) }),
}));
vi.mock("../../payouts/_lib/payouts-client", () => ({
  createPayoutsClient: () => ({
    getBalances: vi.fn(async () => ({
      payout_msisdn: "260970000000",
      escrow_held_ngwee: 0,
      released_available_ngwee: 0,
      reserved_ngwee: 0,
      paid_out_ngwee: 0,
    })),
  }),
}));
vi.mock("../../listings/[id]/edit/_lib/manage-client", () => ({
  createManageClient: () => ({
    countInReview: vi.fn(async () => 0),
    listListings: vi.fn(async () => []),
  }),
}));
vi.mock("../../_components/vendor-nav-capabilities-context", () => ({
  useVendorNavCapabilities: () => ({}),
}));
vi.mock("./orders-queue-client", () => ({
  createOrdersQueueClient: () => ({ getDashboard }),
  readQueueCache: () => null,
  writeQueueCache: vi.fn(),
}));
vi.mock("./order-guidance", () => ({
  useDispatchCutoff: () => null,
}));
vi.mock("../_lib/use-dashboard-refresh", () => ({
  useDashboardRefresh: vi.fn(),
}));
vi.mock("next-intl", () => ({
  useTranslations: (ns?: string) => (key: string) => (ns ? `${ns}.${key}` : key),
}));
vi.mock("next/link", () => ({
  default: ({
    href,
    children,
    className,
  }: {
    href: string;
    children: React.ReactNode;
    className?: string;
  }) => (
    <a href={href} className={className}>
      {children}
    </a>
  ),
}));

import { VendorHomeView } from "./vendor-home-view";

afterEach(() => {
  cleanup();
  getDashboard.mockReset();
});

describe("VendorHomeView (P7 / V119)", () => {
  it("shows error state with retry when the dashboard fails to load", async () => {
    getDashboard.mockRejectedValue(new ApiError("network_error", "network_error", { status: 0 }));
    render(<VendorHomeView locale="en" />);
    expect(await screen.findByTestId("vendor-error-state")).toBeTruthy();
    expect(screen.getByText("vendor.home.errors.loadFailed")).toBeTruthy();
  });

  it("renders the dashboard shell without horizontal overflow classes missing", async () => {
    getDashboard.mockResolvedValue({
      needs_action: [],
      queue_counts: { needs_action: 0 },
      takings_ngwee: 0,
      business_archetype: null,
      archetype: null,
    });
    const { container } = render(<VendorHomeView locale="en" />);
    await screen.findByTestId("vendor-home-stat-customers-paid");
    const root = container.firstElementChild;
    expect(root?.className).toMatch(/overflow-x-clip/);
    expect(root?.className).toMatch(/min-w-0/);
  });
});
