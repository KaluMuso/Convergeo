// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { EscrowPanel } from "./EscrowPanel";

import type { OrderDetail } from "./api";

const request = vi.fn();

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string, values?: Record<string, unknown>) =>
    values ? `${key}:${JSON.stringify(values)}` : key,
}));
vi.mock("./api", () => ({
  MANUAL_ESCROW_CONFIRMATION: "POST MANUAL ESCROW",
  ordersApi: { request: (...args: unknown[]) => request(...args) },
}));

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

async function mount() {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  const order = { id: "o1", ledger: [] } as unknown as OrderDetail;
  await act(async () => {
    root.render(<EscrowPanel order={order} onSuccess={vi.fn()} />);
  });
  return host;
}

async function type(el: Element | null, value: string) {
  const proto =
    el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
  await act(async () => {
    setter?.call(el, value);
    el?.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

async function choose(el: Element | null, value: string) {
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value")?.set?.call(el, value);
    el?.dispatchEvent(new Event("change", { bubbles: true }));
  });
}

describe("EscrowPanel manual escrow", () => {
  beforeEach(() => {
    request.mockReset();
    request.mockResolvedValue({});
    document.body.innerHTML = "";
  });

  it("has no preselected operation and the submit stays disabled until chosen", async () => {
    const host = await mount();
    const select = host.querySelector("select") as HTMLSelectElement;
    expect(select.value).toBe("");
    await type(host.querySelector('[data-testid="escrow-amount"]'), "150");
    await type(host.querySelector("textarea"), "reason");
    const phrase = host.querySelectorAll("input")[1];
    await type(phrase ?? null, "POST MANUAL ESCROW");
    const submit = host.querySelector("button") as HTMLButtonElement;
    expect(submit.disabled).toBe(true);
    await choose(select, "release");
    expect(submit.disabled).toBe(false);
  });

  it("reads the amount as Kwacha: 150 posts 15000 ngwee, shown as a K preview", async () => {
    const host = await mount();
    await choose(host.querySelector("select"), "hold");
    await type(host.querySelector('[data-testid="escrow-amount"]'), "150");
    expect(host.querySelector('[data-testid="escrow-amount-preview"]')?.textContent).toContain(
      "K150",
    );
    await type(host.querySelector("textarea"), "why");
    await type(host.querySelectorAll("input")[1] ?? null, "POST MANUAL ESCROW");
    await act(async () => {
      (host.querySelector("button") as HTMLButtonElement).click();
    });
    const body = JSON.parse((request.mock.calls[0]?.[1] as { body: string }).body);
    expect(body.amount_ngwee).toBe(15000);
    expect(body.operation).toBe("hold");
  });

  it("rejects non-Kwacha input and sends nothing", async () => {
    const host = await mount();
    await choose(host.querySelector("select"), "hold");
    await type(host.querySelector('[data-testid="escrow-amount"]'), "12,50");
    await type(host.querySelector("textarea"), "why");
    await type(host.querySelectorAll("input")[1] ?? null, "POST MANUAL ESCROW");
    await act(async () => {
      (host.querySelector("button") as HTMLButtonElement).click();
    });
    expect(request).not.toHaveBeenCalled();
  });
});
