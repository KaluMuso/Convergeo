// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DeliveryZoneEditor } from "./DeliveryZoneEditor";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const request = vi.fn();

vi.mock("next-intl", () => {
  const t = (key: string) => key;
  return { useTranslations: () => t };
});
vi.mock("@vergeo/ui/src/toast", () => ({ emitToastKey: vi.fn() }));
vi.mock("../../_components/ConfirmModal", () => ({
  ConfirmModal: (props: { open: boolean; onConfirm: () => Promise<unknown> }) =>
    props.open ? (
      <button data-testid="zone-confirm" onClick={() => void props.onConfirm()} />
    ) : null,
}));
vi.mock("./api", () => ({
  configApi: { request: (...args: unknown[]) => request(...args) },
}));

let root: Root | undefined;

async function mount() {
  const host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  await act(async () => {
    root!.render(<DeliveryZoneEditor />);
    await Promise.resolve();
  });
}

beforeEach(() => {
  request.mockReset();
});

afterEach(async () => {
  await act(async () => root?.unmount());
  document.body.innerHTML = "";
});

describe("DeliveryZoneEditor", () => {
  it("shows phone-width zone cards instead of a wide table", async () => {
    request.mockResolvedValue([
      { zone_key: "lusaka_core", label: "Lusaka core", fee_ngwee: 1500, active: true },
    ]);
    await mount();
    expect(
      document.body.querySelector("[data-testid='delivery-zone-card-lusaka_core']"),
    ).not.toBeNull();
    expect(document.body.querySelector("table")?.parentElement?.className).toContain("hidden");
  });

  it("shows the empty state when no zones exist", async () => {
    request.mockResolvedValue([]);
    await mount();
    expect(document.body.querySelector("[data-testid='delivery-zones-empty']")).not.toBeNull();
  });

  const zone = { zone_key: "lusaka_core", label: "Lusaka core", fee_ngwee: 1500, active: true };

  function feeInput() {
    return document.body.querySelector<HTMLInputElement>("#zone-fee-lusaka_core")!;
  }
  async function typeFee(value: string) {
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
    await act(async () => {
      setter.call(feeInput(), value);
      feeInput().dispatchEvent(new Event("input", { bubbles: true }));
    });
  }
  async function clickSave() {
    await act(async () => {
      document.body
        .querySelector<HTMLElement>("[data-testid='delivery-zone-card-lusaka_core'] button")!
        .click();
    });
  }
  const patches = () => request.mock.calls.filter(([, init]) => init?.method === "PATCH");

  it("shows the fee in kwacha and saves it as ngwee", async () => {
    request.mockResolvedValue([zone]);
    await mount();
    expect(feeInput().value).toBe("15");
    await typeFee("25.50");
    await clickSave();
    expect(JSON.parse(patches()[0]![1].body).fee_ngwee).toBe(2550);
  });

  it("refuses an empty fee box instead of saving it as free", async () => {
    request.mockResolvedValue([zone]);
    await mount();
    await typeFee("");
    await clickSave();
    expect(patches()).toHaveLength(0);
    expect(document.body.querySelector("[data-testid='delivery-zone-form-error']")).not.toBeNull();
  });

  it("refuses text that is not an amount", async () => {
    request.mockResolvedValue([zone]);
    await mount();
    await typeFee("abc");
    await clickSave();
    expect(patches()).toHaveLength(0);
  });

  it("asks before switching a zone off", async () => {
    request.mockResolvedValue([zone]);
    await mount();
    await act(async () => {
      document.body.querySelector<HTMLInputElement>("#zone-active-lusaka_core")!.click();
    });
    await clickSave();
    expect(patches()).toHaveLength(0);
    await act(async () => {
      document.body.querySelector<HTMLElement>("[data-testid='zone-confirm']")!.click();
    });
    expect(patches()).toHaveLength(1);
    expect(JSON.parse(patches()[0]![1].body).active).toBe(false);
  });

  it("asks before a paid zone becomes free", async () => {
    request.mockResolvedValue([zone]);
    await mount();
    await typeFee("0");
    await clickSave();
    expect(patches()).toHaveLength(0);
    expect(document.body.querySelector("[data-testid='zone-confirm']")).not.toBeNull();
  });

  it("refuses a decimal comma instead of reading it as thousands", async () => {
    request.mockResolvedValue([zone]);
    await mount();
    await typeFee("25,50");
    await clickSave();
    expect(patches()).toHaveLength(0);
    expect(document.body.querySelector("[data-testid='delivery-zone-form-error']")).not.toBeNull();
  });

  it("accepts thousands grouping", async () => {
    request.mockResolvedValue([zone]);
    await mount();
    await typeFee("1,250");
    await clickSave();
    expect(JSON.parse(patches()[0]![1].body).fee_ngwee).toBe(125000);
  });

  it("sends a zero fee only after the free-delivery question is confirmed", async () => {
    request.mockResolvedValue([zone]);
    await mount();
    await typeFee("0");
    await clickSave();
    await act(async () => {
      document.body.querySelector<HTMLElement>("[data-testid='zone-confirm']")!.click();
    });
    expect(JSON.parse(patches()[0]![1].body).fee_ngwee).toBe(0);
  });

  it("keeps the typed values when the save fails", async () => {
    request.mockImplementation(async (_path: string, init?: { method?: string }) => {
      if (init?.method === "PATCH") throw new Error("boom");
      return [zone];
    });
    await mount();
    await typeFee("30");
    await clickSave();
    expect(patches()).toHaveLength(1);
    expect(feeInput().value).toBe("30");
  });
});
