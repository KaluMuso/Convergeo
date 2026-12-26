// @vitest-environment jsdom
import { ApiError } from "@vergeo/config";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DispatchCard } from "./DispatchCard";

import type { Dispatch } from "./dispatch-board-model";

const request = vi.fn();
const translate = (key: string) => key;
vi.mock("next-intl", () => ({
  useTranslations: () => translate,
  useLocale: () => "en",
}));
const permissions = vi.hoisted(() => ({ unrestricted: true }));
vi.mock("../../../../lib/roles-api", () => ({ useAdminPermissions: () => permissions }));
vi.mock("./api", () => ({
  ordersApi: { request: (...args: unknown[]) => request(...args) },
}));

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const DISPATCH = {
  id: "d1",
  order_id: "o1",
  order_reference: "ORD-1",
  courier_name: "Rider",
  status: "picked_up",
  allowed_next: ["delivered"],
  cod_amount_ngwee: 0,
  quoted_price_ngwee: null,
  notify_count: 0,
  requested_at: "2026-12-24T09:00:00.000Z",
  vendor_name: "Shop",
  order_status: "shipped",
  handover_locked: false,
} as unknown as Dispatch;

const onChanged = vi.fn();
let host: HTMLElement;

async function type(field: HTMLInputElement | HTMLTextAreaElement, value: string) {
  const proto = field instanceof HTMLTextAreaElement ? HTMLTextAreaElement : HTMLInputElement;
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto.prototype, "value")?.set?.call(field, value);
    field.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

const reasonField = () => host.querySelector<HTMLTextAreaElement>('[data-testid="pin-reason"]');
const submit = () =>
  act(async () => {
    host
      .querySelector("form")
      ?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
  });

function body(call: number): Record<string, unknown> {
  return JSON.parse((request.mock.calls[call]?.[1] as { body: string }).body);
}

describe.each([
  ["complete", "/admin/dispatch/requests/d1/complete"],
  ["deliverWithPhoto", "/admin/dispatch/requests/d1/transition"],
])("DispatchCard %s without the buyer's delivery PIN", (action, path) => {
  beforeEach(async () => {
    request.mockReset();
    permissions.unrestricted = true;
    onChanged.mockReset();
    document.body.innerHTML = "";
    host = document.createElement("div");
    document.body.appendChild(host);
    await act(async () => {
      createRoot(host).render(
        <DispatchCard
          dispatch={DISPATCH}
          flagEnabled
          doorPaymentEnabled={false}
          onChanged={onChanged}
        />,
      );
    });
    await act(async () => {
      host.querySelector<HTMLButtonElement>(`[data-testid="dispatch-action-${action}"]`)?.click();
    });
    const inputs = host.querySelectorAll<HTMLInputElement>("form input");
    await type(inputs[inputs.length - 1] as HTMLInputElement, "proof/photo_1");
  });

  it("asks for a written reason only after the API refuses, then sends it", async () => {
    expect(reasonField()).toBeNull();
    request.mockRejectedValueOnce(new ApiError("delivery_pin_required", "PIN", { status: 409 }));
    await submit();
    expect(request.mock.calls[0]?.[0]).toBe(path);
    expect(body(0)).not.toHaveProperty("pin_override_reason");
    expect(host.textContent).toContain("required");

    await type(reasonField() as HTMLTextAreaElement, "short");
    await submit();
    expect(request).toHaveBeenCalledTimes(1);
    expect(host.textContent).toContain("tooShort");

    await type(reasonField() as HTMLTextAreaElement, "Buyer confirmed by phone");
    request.mockResolvedValueOnce({});
    await submit();
    expect(body(1).pin_override_reason).toBe("Buyer confirmed by phone");
    expect(onChanged).toHaveBeenCalledTimes(1);
  });

  it("does not ask a limited login for a reason it may not give", async () => {
    permissions.unrestricted = false;
    const inputs = host.querySelectorAll<HTMLInputElement>("form input");
    await type(inputs[inputs.length - 1] as HTMLInputElement, "proof/photo_2");
    request.mockRejectedValueOnce(new ApiError("delivery_pin_required", "PIN", { status: 409 }));
    await submit();
    expect(host.textContent).toContain("forbidden");
    expect(reasonField()).toBeNull();
  });

  it("leaves the reason out when the customer's handover code is entered instead", async () => {
    if (action !== "complete") return;
    request.mockRejectedValueOnce(new ApiError("delivery_pin_required", "PIN", { status: 409 }));
    await submit();
    await type(reasonField() as HTMLTextAreaElement, "Buyer confirmed by phone");
    await type(host.querySelector("form input") as HTMLInputElement, "123456");
    expect(reasonField()).toBeNull();
    request.mockResolvedValueOnce({});
    await submit();
    expect(body(1).handover_code).toBe("123456");
    expect(body(1)).not.toHaveProperty("pin_override_reason");
  });
});
