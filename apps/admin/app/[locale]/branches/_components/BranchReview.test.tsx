// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { BranchReview } from "./BranchReview";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const request = vi.fn();
let unrestricted = true;

vi.mock("next-intl", () => {
  const t = (key: string) => key;
  return { useTranslations: () => t };
});
vi.mock("next/link", () => ({
  default: ({ children, href }: { children: React.ReactNode; href: string }) => (
    <a href={href}>{children}</a>
  ),
}));
vi.mock("../../../../lib/roles-api", () => ({
  useAdminPermissions: () => ({ unrestricted }),
}));
vi.mock("./api", () => ({
  branchesApi: { request: (...args: unknown[]) => request(...args) },
  decisionErrorKey: () => "branches.errors.saveFailed",
  mapsUrl: () => "https://maps.test",
  safeEvidenceUrl: () => null,
}));
vi.mock("./FlagList", () => ({
  FlagList: () => <div data-testid="flag-list-stub" />,
}));

const DETAIL = {
  id: "branch-1",
  slug: "kabulonga-hub",
  display_name: "Kabulonga Hub",
  status: "pending",
  branch_status: "pending_review",
  branch_kind: "physical" as const,
  business: {
    id: "biz-1",
    legal_name: "Hub Ltd",
    registration_type: "PACRA",
    pacra_number: "12345",
    pacra_verified_at: null,
  },
  owner_kyc_approved: true,
  contact_phone: "+260971111111",
  contact_email: null,
  payout_msisdn_masked: "****1111",
  payout_rail: "mtn",
  payout_on_hold: false,
  location: null,
  plan: null,
  evidence: [],
  flags: [],
  siblings: [],
  history: [{ from_status: null, to_status: "pending_review", note: null, created_at: null }],
};

let root: Root | undefined;
let container: HTMLDivElement | undefined;

async function mount() {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => {
    root!.render(<BranchReview locale="en" branchId="branch-1" />);
    await Promise.resolve();
  });
}

beforeEach(() => {
  unrestricted = true;
  request.mockReset();
  request.mockResolvedValue(DETAIL);
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  document.body.innerHTML = "";
});

describe("BranchReview", () => {
  it("loads branch detail and exposes review actions with 360px-friendly layout", async () => {
    await mount();
    const shell = document.body.querySelector("[data-testid='branch-review']");
    expect(shell?.className).toContain("min-w-0");
    expect(document.body.textContent).toContain("Kabulonga Hub");
    const approve = Array.from(document.body.querySelectorAll("button")).find((button) =>
      button.textContent?.includes("branches.actions.approve"),
    );
    expect(approve).toBeTruthy();
    expect(approve?.className).toContain("min-h-11");
    expect(document.body.querySelector("#branch-review-note")).not.toBeNull();
  });

  const approveButton = () =>
    Array.from(document.body.querySelectorAll("button")).find((button) =>
      button.textContent?.includes("branches.actions.approve"),
    );

  it("shows no Approve button to a reviewer who is not a full admin", async () => {
    unrestricted = false;
    await mount();
    expect(approveButton()).toBeUndefined();
    expect(document.body.textContent).toContain("branches.detail.adminOnly");
    expect(document.body.textContent).toContain("branches.actions.reject");
  });

  it("keeps Approve off for a confirmed duplicate", async () => {
    request.mockResolvedValue({ ...DETAIL, flags: [{ id: "f-1", status: "confirmed" }] });
    await mount();
    expect(approveButton()?.disabled).toBe(true);
    expect(document.body.textContent).toContain("branches.errors.confirmedDuplicate");
  });
});
