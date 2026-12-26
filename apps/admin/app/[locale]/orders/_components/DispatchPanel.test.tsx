// @vitest-environment jsdom
import { ApiError } from "@vergeo/config";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DispatchPanel } from "./DispatchPanel";

import type { OrderDetail } from "./api";

const request = vi.fn();
const translate = (key: string) => key;
vi.mock("next-intl", () => ({ useTranslations: () => translate }));
const permissions = vi.hoisted(() => ({ unrestricted: true }));
vi.mock("../../../../lib/roles-api", () => ({ useAdminPermissions: () => permissions }));
vi.mock("./api", () => ({
  ordersApi: { request: (...args: unknown[]) => request(...args) },
}));

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const ORDER = { id: "o1", cod: false } as unknown as OrderDetail;
const onSuccess = vi.fn();
let host: HTMLElement;

async function mount() {
  host = document.createElement("div");
  document.body.appendChild(host);
  await act(async () => {
    createRoot(host).render(
      <DispatchPanel order={ORDER} events={["mark_delivered"]} onSuccess={onSuccess} />,
    );
  });
}

const submitButton = () => host.querySelector("button") as HTMLButtonElement;
const reasonField = () => host.querySelector<HTMLTextAreaElement>('[data-testid="pin-reason"]');

async function type(field: HTMLInputElement | HTMLTextAreaElement, value: string) {
  const proto = field instanceof HTMLTextAreaElement ? HTMLTextAreaElement : HTMLInputElement;
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto.prototype, "value")?.set?.call(field, value);
    field.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

async function tickAndSubmit() {
  await act(async () => {
    host.querySelector<HTMLInputElement>('[data-testid="dispatch-confirm-manual"]')?.click();
  });
  await act(async () => submitButton().click());
}

function body(call: number): Record<string, unknown> {
  return JSON.parse((request.mock.calls[call]?.[1] as { body: string }).body);
}

describe("DispatchPanel without the buyer's delivery PIN", () => {
  beforeEach(async () => {
    request.mockReset();
    permissions.unrestricted = true;
    onSuccess.mockReset();
    document.body.innerHTML = "";
    await mount();
    // The first text box is the courier's name.
    await type(host.querySelector("input") as HTMLInputElement, "Shop rider");
    await type(host.querySelector("textarea") as HTMLTextAreaElement, "Handed over at the gate");
  });

  it("asks for no reason and sends none while the API does not need one", async () => {
    request.mockResolvedValue({});
    expect(reasonField()).toBeNull();
    await tickAndSubmit();
    expect(body(0)).not.toHaveProperty("pin_override_reason");
    expect(onSuccess).toHaveBeenCalledTimes(1);
  });

  it("asks for a written reason after the API refuses, then sends it", async () => {
    request.mockRejectedValueOnce(new ApiError("delivery_pin_required", "PIN", { status: 409 }));
    await tickAndSubmit();
    expect(host.querySelector('[role="alert"]')?.textContent).toBe("required");
    expect(onSuccess).not.toHaveBeenCalled();

    await type(reasonField() as HTMLTextAreaElement, "too short");
    await act(async () => {
      host.querySelector<HTMLInputElement>('[data-testid="dispatch-confirm-manual"]')?.click();
    });
    expect(submitButton().disabled).toBe(true);

    await type(reasonField() as HTMLTextAreaElement, "  Buyer confirmed by phone  ");
    request.mockResolvedValueOnce({});
    await act(async () => submitButton().click());
    expect(body(1).pin_override_reason).toBe("Buyer confirmed by phone");
    expect(onSuccess).toHaveBeenCalledTimes(1);
    expect(reasonField()).toBeNull();
  });

  it("says when only a full admin may do it", async () => {
    request.mockRejectedValue(
      new ApiError("delivery_pin_override_forbidden", "No", { status: 403 }),
    );
    await tickAndSubmit();
    expect(host.textContent).toContain("forbidden");
  });

  it("does not ask a limited login for a reason it may not give", async () => {
    permissions.unrestricted = false;
    request.mockRejectedValueOnce(new ApiError("delivery_pin_required", "PIN", { status: 409 }));
    await tickAndSubmit();
    expect(host.textContent).toContain("forbidden");
    expect(reasonField()).toBeNull();
  });
});
