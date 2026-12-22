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
});
