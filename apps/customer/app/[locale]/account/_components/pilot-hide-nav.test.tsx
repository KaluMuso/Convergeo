import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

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
    expect(screen.getByRole("link", { name: "Orders" })).toBeTruthy();
  });
});