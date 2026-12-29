// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { OrdersTodayBoard } from "./OrdersTodayBoard";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const { ordersRequest } = vi.hoisted(() => ({
  ordersRequest: vi.fn(),
}));

vi.mock("next-intl", () => {
  const t = (key: string) => key;
  return { useTranslations: () => t };
});
vi.mock("../../_components/api", () => ({
  ordersApi: {
    request: ordersRequest,
  },
}));

let root: Root | undefined;

async function mount() {
  const host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  await act(async () => {
    root!.render(<OrdersTodayBoard locale="en" />);
    await Promise.resolve();
  });
  await act(async () => {
    await Promise.resolve();
  });
}

beforeEach(() => {
  ordersRequest.mockReset();
});

afterEach(async () => {
  await act(async () => root?.unmount());
  document.body.innerHTML = "";
});

describe("OrdersTodayBoard client states", () => {
  it("shows try again when the board load fails", async () => {
    ordersRequest.mockRejectedValue(new Error("network"));
    await mount();
    expect(document.body.querySelector("[data-testid='admin-load-error']")).not.toBeNull();
    expect(document.body.textContent).toContain("error");
  });

  it("shows try again when the board has no payload", async () => {
    ordersRequest.mockResolvedValue(null);
    await mount();
    expect(document.body.querySelector("[data-testid='admin-load-error']")).not.toBeNull();
    expect(document.body.textContent).toContain("unavailable");
  });
});
