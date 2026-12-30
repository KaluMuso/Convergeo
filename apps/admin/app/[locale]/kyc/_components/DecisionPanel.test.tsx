// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DecisionPanel } from "./DecisionPanel";

import type { KycDetail } from "./api";
import type { Root } from "react-dom/client";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

vi.mock("next-intl", () => ({
  useLocale: () => "en",
  useTranslations: () => (key: string) => key,
}));
vi.mock("../../_components/ConfirmModal", () => ({ ConfirmModal: () => null }));
vi.mock("./api", () => ({ kycApi: { request: vi.fn() } }));

let root: Root | undefined;
let host: HTMLDivElement | undefined;

async function mount(mayApprove: boolean) {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  const detail = { id: "k-1", status: "under_review", tier: 1 } as KycDetail;
  await act(async () => {
    root!.render(
      <DecisionPanel
        detail={detail}
        mayApprove={mayApprove}
        checklistComplete
        onDecided={vi.fn()}
      />,
    );
  });
  return Array.from(host.querySelectorAll("button")).map((button) => button.textContent);
}

afterEach(async () => {
  await act(async () => root?.unmount());
  host?.remove();
});

describe("KYC DecisionPanel", () => {
  it("offers Approve to a full admin", async () => {
    expect(await mount(true)).toEqual(["approve", "reject", "requestResubmit"]);
    expect(host!.querySelector('[data-testid="checklist-hint"]')).toBeNull();
  });

  it("hides Approve from other reviewers and says why", async () => {
    expect(await mount(false)).toEqual(["reject", "requestResubmit"]);
    expect(host!.querySelector('[data-testid="checklist-hint"]')?.textContent).toBe("adminOnly");
  });
});
