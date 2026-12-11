// @vitest-environment jsdom
import { ApiError } from "@vergeo/config";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DecisionPanel } from "./DecisionPanel";

import type { DisputeDetail } from "./api";

const request = vi.fn();

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string, values?: Record<string, unknown>) =>
    values ? `${key}:${JSON.stringify(values)}` : key,
}));
vi.mock("./api", () => ({
  disputesApi: { request: (...args: unknown[]) => request(...args) },
}));
const posture = vi.hoisted(() => ({ on: false }));
vi.mock("../../../../lib/payout-posture", () => ({
  payoutsEnabled: () => posture.on,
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

async function mount(status: string, onDecided = vi.fn(), decidable = true) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(<DecisionPanel detail={{ ...detail(status), decidable }} onDecided={onDecided} />);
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
      expect(host.querySelector('[data-testid="dispute-decision-form"]')).toBeNull();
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
    expect(onDecided).toHaveBeenCalledWith("escalated");
  });

  it("shows the decision form once under_review", async () => {
    const { host } = await mount("under_review");
    expect(host.querySelector('[data-testid="dispute-escalate"]')).toBeNull();
    expect(host.querySelector('[data-testid="dispute-decision-form"]')).not.toBeNull();
  });

  it.each(["rejected", "resolved_release"])("shows neither step when %s", async (status) => {
    const { host } = await mount(status, vi.fn(), false);
    expect(host.querySelector('[data-testid="dispute-escalate"]')).toBeNull();
    expect(host.querySelector('[data-testid="dispute-decision-form"]')).toBeNull();
  });

  async function typeNote(host: HTMLElement) {
    const area = host.querySelector("textarea") as HTMLTextAreaElement;
    const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!;
    await act(async () => {
      setter.call(area, "note");
      area.dispatchEvent(new Event("input", { bubbles: true }));
    });
  }

  it("shows an error and does not refresh when escalate fails", async () => {
    request.mockRejectedValue(new Error("boom"));
    const { host, onDecided } = await mount("open");
    await typeNote(host);
    await act(async () => (host.querySelector("button") as HTMLButtonElement).click());
    expect(host.querySelector('[role="alert"]')?.textContent).toBe("escalateFailure");
    expect(onDecided).not.toHaveBeenCalled();
  });

  it("reloads on a 409 (already escalated by another admin)", async () => {
    request.mockRejectedValue(
      new ApiError("dispute_invalid_transition", "conflict", { status: 409 }),
    );
    const { host, onDecided } = await mount("open");
    await typeNote(host);
    await act(async () => (host.querySelector("button") as HTMLButtonElement).click());
    expect(onDecided).toHaveBeenCalledTimes(1);
    expect(host.querySelector('[role="alert"]')).toBeNull();
  });

  it("disables the button while the request is pending", async () => {
    let resolve!: (v: unknown) => void;
    request.mockReturnValue(new Promise((r) => (resolve = r)));
    const { host } = await mount("open");
    await typeNote(host);
    const button = host.querySelector("button") as HTMLButtonElement;
    await act(async () => button.click());
    expect(button.disabled).toBe(true);
    await act(async () => resolve({}));
    expect(button.disabled).toBe(false);
  });
});

describe("DecisionPanel refund destination (#1194)", () => {
  beforeEach(() => {
    request.mockReset();
    document.body.innerHTML = "";
  });

  it("has no phone input (refund destination is resolved server-side)", async () => {
    const { host } = await mount("under_review");
    expect(host.querySelector('input[type="tel"]')).toBeNull();
  });
});

describe("DecisionPanel outcome choice and Kwacha input (Duet #1, #2)", () => {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
  const areaSetter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!;

  beforeEach(() => {
    request.mockReset();
    request.mockResolvedValue({});
    document.body.innerHTML = "";
    posture.on = true;
  });

  const radio = (host: HTMLElement, value: string) =>
    host.querySelector(`input[name="decision"][value="${value}"]`) as HTMLInputElement;
  const buttons = (host: HTMLElement) => Array.from(host.querySelectorAll("button"));
  const reviewButton = (host: HTMLElement) =>
    buttons(host).find((b) => b.textContent === "review") as HTMLButtonElement;

  async function fill(host: HTMLElement, note = "ok") {
    const area = host.querySelector("textarea") as HTMLTextAreaElement;
    await act(async () => {
      areaSetter.call(area, note);
      area.dispatchEvent(new Event("input", { bubbles: true }));
    });
  }

  it("pre-selects no outcome and cannot be reviewed until one is chosen", async () => {
    const { host } = await mount("under_review");
    for (const value of ["full_refund", "partial_refund", "release"]) {
      expect(radio(host, value).checked).toBe(false);
    }
    expect(reviewButton(host).disabled).toBe(true);
    await fill(host);
    await act(async () => reviewButton(host).click());
    expect(request).not.toHaveBeenCalled();
  });

  it("never sends a decision without an explicit choice, even with payouts off", async () => {
    posture.on = false;
    const { host } = await mount("under_review");
    expect(radio(host, "release").checked).toBe(false);
    expect(reviewButton(host).disabled).toBe(true);
  });

  async function choosePartial(host: HTMLElement, typed: string) {
    await act(async () => radio(host, "partial_refund").click());
    const input = host.querySelector('[data-testid="partial-kwacha"]') as HTMLInputElement;
    await act(async () => {
      setter.call(input, typed);
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await fill(host);
  }

  it("treats the partial input as Kwacha: typing 5 sends 500 ngwee, not 5", async () => {
    const { host } = await mount("under_review");
    await choosePartial(host, "5");
    await act(async () => reviewButton(host).click());
    // Confirm screen shows the Kwacha amount before anything is sent.
    expect(request).not.toHaveBeenCalled();
    expect(document.body.textContent).toContain("K5.00");
    const confirm = Array.from(document.querySelectorAll("button")).find(
      (b) => b.textContent === "submit",
    ) as HTMLButtonElement;
    await act(async () => confirm.click());
    const sent = JSON.parse((request.mock.calls[0]?.[1] as { body: string }).body);
    expect(sent.partial_refund_ngwee).toBe(500);
    expect(sent.decision).toBe("partial_refund");
  });

  it("converts decimals exactly (1.10 -> 110 ngwee)", async () => {
    const { host } = await mount("under_review");
    await choosePartial(host, "1.10");
    await act(async () => reviewButton(host).click());
    const confirm = Array.from(document.querySelectorAll("button")).find(
      (b) => b.textContent === "submit",
    ) as HTMLButtonElement;
    await act(async () => confirm.click());
    expect(
      JSON.parse((request.mock.calls[0]?.[1] as { body: string }).body).partial_refund_ngwee,
    ).toBe(110);
  });

  it.each(["", "abc", "0", "1.234", "11"])(
    "rejects invalid or too-high amount %j",
    async (typed) => {
      const { host } = await mount("under_review"); // order total is K10.00 (1000 ngwee)
      await choosePartial(host, typed);
      await act(async () => reviewButton(host).click());
      expect(request).not.toHaveBeenCalled();
      expect(host.querySelector('[role="alert"]')).not.toBeNull();
    },
  );
});
