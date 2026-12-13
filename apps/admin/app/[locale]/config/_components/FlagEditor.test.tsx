// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { FlagEditor } from "./FlagEditor";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const requestMock = vi.hoisted(() => vi.fn());
const stableT = vi.hoisted(() => Object.assign((key: string) => key, { has: () => true }));

vi.mock("./api", () => ({
  configApi: {
    request: (...args: unknown[]) => requestMock(...args),
  },
}));

vi.mock("@vergeo/ui/src/toast", () => ({
  emitToastKey: vi.fn(),
}));

vi.mock("next-intl", () => ({
  useTranslations: () => stableT,
}));

const SAMPLE_FLAGS = [
  {
    flag: "abandoned_cart",
    enabled: false,
    description: "Abandoned-cart nudges",
  },
  {
    flag: "coupons",
    enabled: false,
    description: "Coupon codes at checkout",
  },
  {
    flag: "checkout_unverified_contact_phone",
    enabled: true,
    description: "Unverified contact phone pilot",
  },
];

let root: Root | undefined;
let container: HTMLDivElement | undefined;

async function renderEditor() {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => {
    root?.render(<FlagEditor />);
    await Promise.resolve();
  });
}

async function waitForSwitch(flag: string) {
  for (let attempt = 0; attempt < 30; attempt += 1) {
    const input = document.body.querySelector<HTMLInputElement>(
      `[data-testid="flag-switch-${flag}"]`,
    );
    if (input) {
      return input;
    }
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
  }
  throw new Error(`timed out waiting for flag switch ${flag}`);
}

async function toggleSwitch(flag: string, enabled: boolean) {
  const input = await waitForSwitch(flag);
  await act(async () => {
    if (input.checked !== enabled) {
      input.click();
    }
  });
}

async function clickConfirm() {
  const dialog = document.body.querySelector('[data-testid="confirm-diff-dialog"]');
  if (!dialog) {
    throw new Error("missing confirm dialog");
  }
  const buttons = dialog.querySelectorAll("button");
  const button = buttons.item(buttons.length - 1) as HTMLButtonElement;
  await act(async () => {
    button.click();
    await Promise.resolve();
  });
}

beforeEach(() => {
  requestMock.mockReset();
  requestMock.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path === "/admin/config/flags" && init === undefined) {
      return SAMPLE_FLAGS;
    }
    return {};
  });
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
});

describe("FlagEditor", () => {
  it("does not PATCH a money flag until the confirm dialog is accepted", async () => {
    await renderEditor();

    await toggleSwitch("coupons", true);

    const patchesAfterClick = requestMock.mock.calls.filter(
      ([path, init]) =>
        typeof path === "string" &&
        path.startsWith("/admin/config/flags/") &&
        init?.method === "PATCH",
    );
    expect(patchesAfterClick).toHaveLength(0);
    expect(document.body.querySelector('[data-testid="confirm-diff-dialog"]')).toBeTruthy();

    await clickConfirm();

    const patchesAfterConfirm = requestMock.mock.calls.filter(
      ([path, init]) =>
        typeof path === "string" &&
        path === "/admin/config/flags/coupons" &&
        init?.method === "PATCH",
    );
    expect(patchesAfterConfirm).toHaveLength(1);
    expect(JSON.parse(String(patchesAfterConfirm[0]?.[1]?.body))).toEqual({ enabled: true });
  });

  it("renders the money hint on a glass status strip and solid flag rows", async () => {
    await renderEditor();

    const strip = document.body.querySelector('[data-testid="flags-money-status-strip"]');
    expect(strip?.className).toContain("v-glass");
    expect(strip?.className).toContain("v-glass--bar");
    expect(strip?.className).toContain("text-text");

    const row = document.body.querySelector('[data-testid="flag-switch-coupons"]')?.closest("div");
    expect(row?.className).toContain("bg-surface");
    expect(row?.className).not.toContain("v-glass");
  });

  it("PATCHes a non-money flag immediately without a confirm dialog", async () => {
    await renderEditor();

    await toggleSwitch("abandoned_cart", true);

    expect(document.body.querySelector('[data-testid="confirm-diff-dialog"]')).toBeFalsy();

    const patch = requestMock.mock.calls.find(
      ([path, init]) => path === "/admin/config/flags/abandoned_cart" && init?.method === "PATCH",
    );
    expect(patch).toBeTruthy();
    expect(JSON.parse(String(patch?.[1]?.body))).toEqual({ enabled: true });
  });
});
