import { cleanup, render, screen } from "@testing-library/react";
import { ApiError } from "@vergeo/config";
import { afterEach, describe, expect, it, vi } from "vitest";

const getDashboard = vi.fn();
const queueCache = vi.hoisted(() => ({
  value: null as {
    dashboard: {
      needs_action: Array<{
        id: string;
        status: string;
        fulfilment: string;
        total_ngwee: number;
        item_count: number;
        preview_title: string;
        created_at: string;
        available_actions: string[];
        urgency: number;
      }>;
      queue_counts: { needs_action: number };
      takings_ngwee: number;
    };
  } | null,
}));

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
    listListings: vi.fn(async () => [{ status: "draft" }]),
  }),
}));
vi.mock("../../_components/vendor-nav-capabilities-context", () => ({
  useVendorNavCapabilities: () => ({ listings: true }),
}));
vi.mock("./orders-queue-client", () => ({
  createOrdersQueueClient: () => ({ getDashboard }),
  readQueueCache: () => queueCache.value,
  writeQueueCache: vi.fn(),
}));
vi.mock("./order-guidance", () => ({
  useDispatchCutoff: () => null,
  OrderNextStepHint: () => null,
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
  queueCache.value = null;
});

describe("VendorHomeView (P7 / V119)", () => {
  it("keeps draft tasks beside retry when the dashboard fails to load", async () => {
    getDashboard.mockRejectedValue(new ApiError("network_error", "network_error", { status: 0 }));
    render(<VendorHomeView locale="en" />);
    expect(await screen.findByTestId("vendor-error-state")).toBeTruthy();
    expect(screen.getByText("vendor.home.errors.loadFailed")).toBeTruthy();
    expect(await screen.findByText("vendor.home.tasks.items.drafts.title")).toBeTruthy();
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

  it("drops a saved finished order once the live dashboard has nothing to do (#1890)", async () => {
    queueCache.value = {
      dashboard: {
        needs_action: [
          {
            id: "2d9521a0-0000-4000-8000-000000000001",
            status: "confirmed",
            fulfilment: "delivery",
            total_ngwee: 1_000,
            item_count: 1,
            preview_title: "Finished lamp",
            created_at: "2026-12-20T08:00:00Z",
            available_actions: ["pack"],
            urgency: 1,
          },
        ],
        queue_counts: { needs_action: 1 },
        takings_ngwee: 0,
      },
    };
    getDashboard.mockResolvedValue({
      needs_action: [],
      queue_counts: { needs_action: 0 },
      takings_ngwee: 0,
      business_archetype: null,
      archetype: null,
    });
    render(<VendorHomeView locale="en" />);
    await screen.findByTestId("vendor-home-stat-customers-paid");
    expect(screen.queryByText("Finished lamp")).toBeNull();
    expect(screen.getByText("vendor.home.needsAction.emptyTitle")).toBeTruthy();
  });

  it("hides a completed order that still offers pack", async () => {
    getDashboard.mockResolvedValue({
      needs_action: [
        {
          id: "2d9521a0-0000-4000-8000-000000000001",
          status: "completed",
          fulfilment: "delivery",
          total_ngwee: 1_000,
          item_count: 1,
          preview_title: "Finished lamp",
          created_at: "2026-12-20T08:00:00Z",
          available_actions: ["pack"],
          urgency: 1,
        },
      ],
      queue_counts: { needs_action: 0 },
      takings_ngwee: 0,
      business_archetype: null,
      archetype: null,
    });
    render(<VendorHomeView locale="en" />);
    await screen.findByTestId("vendor-home-stat-customers-paid");
    expect(screen.queryByText("Finished lamp")).toBeNull();
  });

  it("shows the full waiting count when the preview is capped at 10", async () => {
    getDashboard.mockResolvedValue({
      needs_action: Array.from({ length: 10 }, (_, index) => ({
        id: `ord-${index}`,
        status: "confirmed",
        fulfilment: "pickup",
        total_ngwee: 1_000,
        item_count: 1,
        preview_title: `Waiting ${index}`,
        created_at: "2026-12-20T08:00:00Z",
        available_actions: ["pack"],
        urgency: index,
      })),
      queue_counts: { needs_action: 11 },
      takings_ngwee: 0,
      business_archetype: null,
      archetype: null,
    });
    render(<VendorHomeView locale="en" />);
    await screen.findByTestId("vendor-home-stat-customers-paid");
    expect(screen.getAllByText("11").length).toBeGreaterThan(0);
    expect(screen.getAllByText(/^Waiting /)).toHaveLength(10);
    expect(screen.queryByText("10")).toBeNull();
  });
});
