// @vitest-environment jsdom
import { ApiError } from "@vergeo/config";
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { KycReviewDialog } from "./KycReviewDialog";

import type { VendorQueueItem } from "./api";
import type { Root } from "react-dom/client";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const request = vi.fn();
let unrestricted = true;
let loadedRecordId = "k-1";

vi.mock("next-intl", () => {
  const t = (key: string) => key; // stable identity: the dialog's load() depends on it
  return { useTranslations: () => t, useLocale: () => "en" };
});
vi.mock("next/link", () => ({
  default: ({ children }: { children: React.ReactNode }) => <a>{children}</a>,
}));
vi.mock("@vergeo/ui/src/modal", () => ({
  Modal: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}));
vi.mock("../../../../lib/roles-api", () => ({
  useAdminPermissions: () => ({ unrestricted }),
}));
vi.mock("./DocViewer", () => ({ DocViewer: () => null }));
vi.mock("./api", () => ({
  kycApi: { request: (...args: unknown[]) => request(...args) },
  loadVendorKycDetail: vi.fn(async () => ({
    kyc_record_id: loadedRecordId,
    documents: [],
    momo_name_match: null,
  })),
}));

let root: Root | undefined;
let host: HTMLDivElement | undefined;

function item(tier: number): VendorQueueItem {
  return {
    vendor_id: "v-1",
    kyc_record_id: "k-1",
    display_name: "Shop",
    slug: "shop",
    vendor_status: "pending_kyc",
    kyc_tier: null,
    kyc_record_status: "submitted",
    tier,
    updated_at: "2026-12-01T08:00:00Z",
    sla_badge: null,
    age_hours: 1,
  };
}

async function mount(tier: number) {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => {
    root!.render(<KycReviewDialog item={item(tier)} onClose={vi.fn()} onComplete={vi.fn()} />);
  });
}

const approveButton = () =>
  Array.from(host!.querySelectorAll("button")).find(
    (b) => b.textContent === "approve",
  ) as HTMLButtonElement;

async function tickAll() {
  for (const box of Array.from(host!.querySelectorAll('input[type="checkbox"]'))) {
    await act(async () => (box as HTMLInputElement).click());
  }
}

beforeEach(() => {
  request.mockReset();
  unrestricted = true;
  loadedRecordId = "k-1";
});
afterEach(async () => {
  await act(async () => root?.unmount());
  host?.remove();
});

describe("KycReviewDialog approve gate", () => {
  it("shows no Approve button to a reviewer who is not a full admin", async () => {
    unrestricted = false;
    await mount(1);
    await tickAll();
    expect(approveButton()).toBeUndefined();
    expect(host!.querySelector('[data-testid="approve-blocked-hint"]')?.textContent).toBe(
      "adminOnly",
    );
    expect(
      Array.from(host!.querySelectorAll("button")).some((b) => b.textContent === "reject"),
    ).toBe(true);
  });

  it("keeps Approve disabled until all four checks are ticked", async () => {
    await mount(1);
    expect(approveButton().disabled).toBe(true);
    expect(host!.querySelector('[data-testid="approve-blocked-hint"]')?.textContent).toBe(
      "checklistHint",
    );
    await tickAll();
    expect(approveButton().disabled).toBe(false);
  });

  it("never enables Approve for a licence-requiring (tier 2) shop", async () => {
    await mount(2);
    await tickAll();
    expect(approveButton().disabled).toBe(true);
    expect(host!.querySelector('[data-testid="approve-blocked-hint"]')?.textContent).toBe(
      "licenceNeedsFullReview",
    );
    expect(request).not.toHaveBeenCalled();
  });

  it("sends the four ticked checks in the approve PATCH payload", async () => {
    request.mockResolvedValue({});
    await mount(1);
    await tickAll();
    await act(async () => approveButton().click());
    const confirm = Array.from(host!.querySelectorAll("button")).find(
      (b) => b.textContent === "approveConfirm",
    ) as HTMLButtonElement;
    await act(async () => confirm.click());
    const [path, init] = request.mock.calls[0] as [string, { method: string; body: string }];
    expect(path).toBe("/admin/vendors/v-1/status");
    expect(JSON.parse(init.body)).toEqual({
      action: "approve",
      kyc_record_id: "k-1",
      checklist: {
        nrc_legible: true,
        name_matches: true,
        selfie_matches: true,
        not_expired: true,
      },
    });
  });

  it("starts the checks again when the shop sent new documents", async () => {
    request.mockRejectedValue(new ApiError("kyc_record_changed", "changed", { status: 409 }));
    await mount(1);
    await tickAll();
    await act(async () => approveButton().click());
    loadedRecordId = "k-2";
    const confirm = Array.from(host!.querySelectorAll("button")).find(
      (b) => b.textContent === "approveConfirm",
    ) as HTMLButtonElement;
    await act(async () => confirm.click());
    expect(host!.querySelector('[role="alert"]')?.textContent).toBe("recordChanged");
    expect(approveButton().disabled).toBe(true);

    request.mockReset();
    request.mockResolvedValue({});
    await tickAll();
    await act(async () => approveButton().click());
    const again = Array.from(host!.querySelectorAll("button")).find(
      (b) => b.textContent === "approveConfirm",
    ) as HTMLButtonElement;
    await act(async () => again.click());
    const [, init] = request.mock.calls[0] as [string, { body: string }];
    expect(JSON.parse(init.body).kyc_record_id).toBe("k-2");
  });
});
