// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { StatusScreen } from "./status-screen";

afterEach(() => cleanup());

const labels = {
  heading: "Your ID check",
  pending: {
    title: "We are checking",
    body: "Hang tight.",
    footnote: "You can close this page.",
  },
  approved: {
    title: "Approved",
    body: "Go list.",
    cta: "Add product",
    t2Link: "T2",
  },
  rejected: {
    title: "Rejected",
    body: "Fix it.",
    reasonLabel: "Reason",
    resubmitCta: "Fix and send again",
    gateNotice: "Hidden",
  },
  resubmit: {
    title: "Send again",
    body: "Update photos.",
    submit: "Send again",
  },
  t2: { stubLabel: "T2", stubBody: "Papers" },
};

describe("StatusScreen pending state", () => {
  it("does not link Back to home for sellers still waiting on ID approval", () => {
    render(
      <StatusScreen
        variant="pending"
        labels={labels}
        dashboardHref="/en"
        listingsHref="/en/listings/new"
        resubmitHref="/en/onboarding"
      />,
    );

    expect(screen.getByText(labels.pending.footnote)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /back to home/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });

  it("still offers resubmit navigation for rejected sellers", () => {
    render(
      <StatusScreen
        variant="rejected"
        rejectionReason="Blurry NRC"
        labels={labels}
        dashboardHref="/en"
        listingsHref="/en/listings/new"
        resubmitHref="/en/onboarding"
      />,
    );

    expect(screen.getByRole("link", { name: labels.rejected.resubmitCta })).toHaveAttribute(
      "href",
      "/en/onboarding",
    );
  });
});
