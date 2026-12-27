// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }),
  usePathname: () => "/en/account",
  useSearchParams: () => new URLSearchParams(),
}));

import { AccountNav } from "./account-nav";

const labels = {
  ariaLabel: "Account",
  overview: "Overview",
  orders: "Orders",
  returns: "Returns",
  rewards: "Rewards",
  tickets: "Tickets",
  jobs: "Jobs",
  quotes: "Quotes",
  enquiries: "Messages",
  saved: "Saved",
  following: "Following",
  addresses: "Addresses",
  preferences: "Preferences",
  profile: "Profile",
  business: "Business",
  privacy: "Privacy",
  signOut: "Sign out",
  signingOut: "Signing out",
};

afterEach(() => cleanup());

describe("AccountNav pilot-hide", () => {
  it("hides saved and business tabs when flags are off", () => {
    render(
      <AccountNav
        locale="en"
        labels={labels}
        showSaved={false}
        showBusiness={false}
        showRewards={false}
      />,
    );
    expect(screen.queryByRole("link", { name: "Saved" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Business" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Tickets" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Jobs" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Quotes" })).toBeNull();
    expect(screen.getByRole("link", { name: "Orders" })).toBeTruthy();
  });

  it("shows tickets, jobs and product quotes when those flags are on", () => {
    render(
      <AccountNav
        locale="en"
        labels={labels}
        showSaved={false}
        showBusiness={false}
        showRewards={false}
        showTickets
        showJobs
        showQuotes
      />,
    );
    expect(screen.getByRole("link", { name: "Tickets" })).toHaveAttribute(
      "href",
      "/en/account/tickets",
    );
    expect(screen.getByRole("link", { name: "Jobs" })).toHaveAttribute("href", "/en/account/jobs");
    expect(screen.getByRole("link", { name: "Quotes" })).toHaveAttribute(
      "href",
      "/en/account/quotes",
    );
  });
});
