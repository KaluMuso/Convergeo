// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mock = vi.hoisted(() => ({
  token: "",
  router: { replace: vi.fn(), push: vi.fn() },
  session: {
    get access_token(): string {
      return mock.token;
    },
    user: { id: "seller-1" },
  },
  flags: { services: false, events: false },
  bootstrap: vi.fn(),
  refresh: vi.fn(),
}));

vi.mock("../../_components/vendor-nav-capabilities-context", () => ({
  useVendorNavCapabilities: () => mock.flags,
}));
vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({
    session: mock.session,
    loading: false,
  }),
}));
vi.mock("next/navigation", () => ({
  useRouter: () => mock.router,
}));
vi.mock("next-intl", () => ({ useTranslations: () => (key: string) => key }));
vi.mock("../_lib/kyc-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../_lib/kyc-client")>()),
  createKycClient: () => ({ bootstrapApplication: mock.bootstrap }),
}));
vi.mock("../_components/kyc-checklist", () => ({
  KycChecklistCard: () => null,
}));
vi.mock("../_lib/vendor-session-refresh", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../_lib/vendor-session-refresh")>()),
  refreshSessionForVendorRole: mock.refresh,
}));

import { StatusPageClient } from "./status-client";

function jwt(roles: string[]): string {
  const payload = btoa(JSON.stringify({ app_metadata: { roles } }))
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
  return `h.${payload}.s`;
}

const approvedApp = {
  kyc_status: "approved",
  kyc_record_id: "rec-1",
  rejection_reason: null,
};

beforeEach(() => {
  mock.refresh.mockReset().mockResolvedValue(true);
  mock.bootstrap.mockReset();
});
afterEach(() => cleanup());

describe("StatusPageClient session refresh wiring", () => {
  it("refreshes the session when approved but the token has no vendor role", async () => {
    mock.token = jwt(["customer"]);
    mock.bootstrap.mockResolvedValue(approvedApp);
    render(<StatusPageClient locale="en" />);
    await waitFor(() => expect(mock.refresh).toHaveBeenCalledWith("seller-1"));
  });

  it("does not refresh when the token already has the vendor role", async () => {
    mock.token = jwt(["customer", "vendor"]);
    mock.bootstrap.mockResolvedValue(approvedApp);
    render(<StatusPageClient locale="en" />);
    await waitFor(() => expect(mock.bootstrap).toHaveBeenCalled());
    expect(mock.refresh).not.toHaveBeenCalled();
  });

  it("does not refresh while the application is still pending", async () => {
    mock.token = jwt(["customer"]);
    mock.bootstrap.mockResolvedValue({
      ...approvedApp,
      kyc_status: "submitted",
    });
    render(<StatusPageClient locale="en" />);
    await waitFor(() => expect(mock.bootstrap).toHaveBeenCalled());
    expect(mock.refresh).not.toHaveBeenCalled();
  });
});

it.each([
  ["services", "service_professional"],
  ["events", "event_organiser"],
] as const)("removes the %s status notice when bookings open", async (feature, archetype) => {
  mock.token = jwt(["customer"]);
  mock.flags = { services: true, events: true, [feature]: false };
  mock.bootstrap.mockResolvedValue({
    ...approvedApp,
    kyc_status: "submitted",
    business_archetype: archetype,
  });
  const view = render(<StatusPageClient locale="en" />);
  await view.findByText("onboarding.bookingsClosed");
  mock.flags[feature] = true;
  view.rerender(<StatusPageClient locale="en" />);
  expect(view.queryByText("onboarding.bookingsClosed")).toBeNull();
});
