import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

const request = vi.fn();
let mockSession: { access_token: string } | null = { access_token: "token" };

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: mockSession, loading: false }),
}));
vi.mock("@vergeo/config", () => ({
  ApiError: class ApiError extends Error {},
  createApiClient: () => ({ request }),
}));
vi.mock("next-intl", () => ({
  useTranslations: (ns?: string) =>
    Object.assign((key: string) => (ns ? `${ns}.${key}` : key), { has: () => false }),
}));

import VendorJobsPage from "./page";

afterEach(() => {
  cleanup();
  request.mockReset();
  mockSession = { access_token: "token" };
});

describe("VendorJobsPage", () => {
  it("shows an error state with retry when loading fails", async () => {
    const user = userEvent.setup();
    request.mockRejectedValueOnce(new Error("network"));
    request.mockResolvedValueOnce({ items: [] });
    render(<VendorJobsPage params={Promise.resolve({ locale: "en" })} />);
    expect(await screen.findByTestId("jobs-error-state")).toBeTruthy();
    await user.click(screen.getByTestId("jobs-error-state-retry"));
    await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
    expect(await screen.findByTestId("jobs-empty-state")).toBeTruthy();
  });

  it("prompts signed-out vendors to sign in", async () => {
    mockSession = null;
    render(<VendorJobsPage params={Promise.resolve({ locale: "en" })} />);
    const signIn = await screen.findByTestId("jobs-sign-in");
    expect(signIn.getAttribute("href")).toBe("/en/login");
  });

  it("shows an empty state when there are no matched jobs", async () => {
    request.mockResolvedValue({ items: [] });
    render(<VendorJobsPage params={Promise.resolve({ locale: "en" })} />);
    expect(await screen.findByTestId("jobs-empty-state")).toBeTruthy();
    expect(screen.getByText("vendor.boards.states.jobs.emptyTitle")).toBeTruthy();
  });

  it("links each matched job card to its detail page", async () => {
    request.mockResolvedValue({
      items: [
        {
          id: "job-7",
          category: "plumbing",
          description: "Fix a tap",
          preferred_date: null,
          budget_band_min_ngwee: null,
          budget_band_max_ngwee: null,
          created_at: "2026-01-01T00:00:00Z",
          own_quote: null,
        },
      ],
    });
    render(<VendorJobsPage params={Promise.resolve({ locale: "fr" })} />);
    const link = await screen.findByText("vendor.jobs.viewJob");
    await vi.waitFor(() => expect(link.closest("a")?.getAttribute("href")).toBe("/fr/jobs/job-7"));
  });
});
