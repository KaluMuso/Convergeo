// @vitest-environment jsdom
import { ApiError } from "@vergeo/config";
import { NextIntlClientProvider } from "next-intl";
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import adminMessages from "../../../../../../packages/i18n/messages/en/admin.json";

import { DispatchCard } from "./DispatchCard";

import type { Dispatch } from "./dispatch-board-model";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const request = vi.fn();
vi.mock("./api", () => ({
  ordersApi: { request: (...args: unknown[]) => request(...args) },
}));

const picked: Dispatch = {
  id: "d1",
  order_id: "o1",
  order_reference: "ord-1",
  courier_partner_id: "c1",
  courier_name: "Walk Rider",
  status: "picked_up",
  allowed_next: ["delivered", "failed"],
  courier_reference: null,
  cod_amount_ngwee: 40_500,
  quoted_price_ngwee: null,
  pod_photo_public_id: null,
  delivered_via: null,
  failure_reason: null,
  notify_count: 0,
  last_notified_at: null,
  requested_at: "2026-12-26T08:00:00Z",
  accepted_at: "2026-12-26T08:05:00Z",
  picked_up_at: "2026-12-26T08:10:00Z",
  delivered_at: null,
  failed_at: null,
  cancelled_at: null,
  vendor_name: "Walk Shop",
  order_status: "shipped",
  delivery_zone: "lusaka_a",
  handover_locked: false,
  direction: "delivery",
};

let root: Root | undefined;
let container: HTMLDivElement;

async function mount(dispatch: Dispatch) {
  root = createRoot(container);
  await act(async () => {
    root!.render(
      <NextIntlClientProvider locale="en" messages={{ admin: adminMessages }}>
        <DispatchCard dispatch={dispatch} flagEnabled onChanged={() => undefined} />
      </NextIntlClientProvider>,
    );
  });
}

const codeInput = () => container.querySelector<HTMLInputElement>("input[maxlength='6']")!;

async function type(input: HTMLInputElement, value: string) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, value);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

async function openComplete() {
  await act(async () => {
    container.querySelector<HTMLElement>("[data-testid='dispatch-action-complete']")!.click();
  });
}

async function submit() {
  await act(async () => {
    container
      .querySelector("form")!
      .dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
  });
}

beforeEach(() => {
  request.mockReset();
  container = document.createElement("div");
  document.body.append(container);
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container.remove();
});

describe("DispatchCard", () => {
  it("keeps the code when the cash is refused, and clears it once saved", async () => {
    request.mockRejectedValueOnce(
      new ApiError("dispatch_cod_mismatch", "mismatch", { status: 422 }),
    );
    await mount(picked);
    await openComplete();
    await type(codeInput(), "123456");
    await submit();
    expect(container.querySelector("[role='alert']")).not.toBeNull();
    expect(codeInput().value).toBe("123456");

    request.mockResolvedValueOnce({});
    await submit();
    expect(request).toHaveBeenCalledTimes(2);
    expect(container.textContent).toContain(adminMessages.dispatch.complete.success);
    await openComplete();
    expect(codeInput().value).toBe("");
  });

  it("asks for a code or a photo when both are empty", async () => {
    await mount(picked);
    await openComplete();
    await submit();
    expect(container.querySelector("[role='alert']")?.textContent).toBe(
      "Enter the customer's 6-digit code, or add a delivery photo.",
    );
    expect(request).not.toHaveBeenCalled();
  });

  it("shows a return as a return, with no word about payment", async () => {
    await mount({ ...picked, direction: "return", cod_amount_ngwee: 0 });
    expect(container.textContent).toContain(adminMessages.dispatch.active.returnJob);
    expect(container.textContent).not.toContain(adminMessages.dispatch.active.prepaid);
    expect(container.querySelector("[data-testid='dispatch-action-returned']")).not.toBeNull();
  });

  it("says the shop has the parcel back, not that a photo proved delivery", async () => {
    await mount({
      ...picked,
      direction: "return",
      status: "delivered",
      delivered_via: "vendor_ack",
      cod_amount_ngwee: 0,
    });
    expect(container.textContent).toContain("The shop has the parcel back");
    expect(container.textContent).not.toContain(adminMessages.dispatch.active.deliveredViaPhoto);
  });

  it.each(["failed", "delivered"] as const)(
    "does not say a rider collects cash once %s",
    async (status) => {
      await mount({ ...picked, status });
      expect(container.textContent).not.toContain("405.00");
    },
  );
});
