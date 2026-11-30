// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DecisionPanel } from "./DecisionPanel";

import type { DisputeDetail } from "./api";

const request = vi.fn();

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string) => key,
}));
vi.mock("./api", () => ({
  disputesApi: { request: (...args: unknown[]) => request(...args) },
}));
vi.mock("../../../../lib/payout-posture", () => ({
  payoutsEnabled: () => false,
}));

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

function detail(status: string): DisputeDetail {
  return {
    id: "d1",
    status,
    decidable: status !== "resolved_release",
    admin_decision: null,
    order: { customer_phone: "0971000000", order_total_ngwee: 1000 },
  } as unknown as DisputeDetail;
}

async function mount(status: string, onDecided = vi.fn()) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(<DecisionPanel detail={detail(status)} onDecided={onDecided} />);
  });
  return { host, onDecided };
}

describe("DecisionPanel escalation", () => {
  beforeEach(() => {
    request.mockReset();
    request.mockResolvedValue({});
    document.body.innerHTML = "";
  });

  it.each(["open", "vendor_responded"])(
    "shows escalate (no decide form) when %s",
    async (status) => {
      const { host } = await mount(status);
      expect(host.querySelector('[data-testid="dispute-escalate"]')).not.toBeNull();
      expect(host.textContent).toContain("escalate");
      expect(host.textContent).not.toContain("review");
      expect(request).not.toHaveBeenCalled();
    },
  );

  it("requires a note before escalating", async () => {
    const { host } = await mount("open");
    const button = host.querySelector("button") as HTMLButtonElement;
    await act(async () => button.click());
    expect(request).not.toHaveBeenCalled();
    expect(host.querySelector('[role="alert"]')?.textContent).toBe("escalateNoteRequired");
  });

  it("posts to escalate (never decide) and refreshes", async () => {
    const { host, onDecided } = await mount("vendor_responded");
    const area = host.querySelector("textarea") as HTMLTextAreaElement;
    const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!;
    await act(async () => {
      setter.call(area, "needs admin review");
      area.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => (host.querySelector("button") as HTMLButtonElement).click());
    expect(request).toHaveBeenCalledTimes(1);
    expect(request.mock.calls[0]?.[0]).toBe("/disputes/d1/escalate");
    expect(JSON.parse((request.mock.calls[0]?.[1] as { body: string }).body)).toEqual({
      note: "needs admin review",
    });
    expect(onDecided).toHaveBeenCalled();
  });

  it("shows the decision form once under_review", async () => {
    const { host } = await mount("under_review");
    expect(host.querySelector('[data-testid="dispute-escalate"]')).toBeNull();
    expect(host.textContent).toContain("review");
  });
});
