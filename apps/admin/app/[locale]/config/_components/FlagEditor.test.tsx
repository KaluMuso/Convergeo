// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { FlagEditor } from "./FlagEditor";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const request = vi.fn();

vi.mock("next-intl", () => {
  const t = (key: string) => key;
  return { useTranslations: () => t };
});
vi.mock("@vergeo/ui/src/toast", () => ({
  emitToastKey: vi.fn(),
}));
vi.mock("@vergeo/ui/src/modal", () => ({
  Modal: ({ children, open }: { children: React.ReactNode; open?: boolean }) =>
    open ? <div data-testid="modal">{children}</div> : null,
}));
vi.mock("./api", () => ({
  configApi: { request: (...args: unknown[]) => request(...args) },
}));

const FLAGS = [
  { flag: "clips", enabled: false, description: "Clips feed" },
  {
    flag: "checkout_unverified_contact_phone",
    enabled: true,
    description: "Checkout phone",
  },
];

let root: Root | undefined;
let container: HTMLDivElement | undefined;

async function mount() {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => {
    root!.render(<FlagEditor />);
    await Promise.resolve();
  });
}

const toggle = (flag: string) =>
  document.body.querySelector(`[data-testid="flag-toggle-${flag}"]`) as HTMLInputElement;

const confirmButton = () =>
  document.body.querySelector('[data-testid="confirm-diff-submit"]') as HTMLButtonElement;

const cancelButton = () =>
  Array.from(document.body.querySelectorAll("button")).find(
    (b) => b.textContent === "common.cancel",
  );

beforeEach(() => {
  request.mockReset();
  request.mockImplementation(async (path: string) => {
    if (path === "/admin/config/flags") return FLAGS;
    return {};
  });
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  document.body.innerHTML = "";
});

describe("FlagEditor confirm toggles", () => {
  it("requires confirm for a dangerous flag and applies only after submit", async () => {
    await mount();
    expect(toggle("checkout_unverified_contact_phone").checked).toBe(true);
    await act(async () => toggle("checkout_unverified_contact_phone").click());
    expect(request).toHaveBeenCalledTimes(1);
    expect(document.body.querySelector('[data-testid="confirm-dangerous-hint"]')).not.toBeNull();
    expect(toggle("checkout_unverified_contact_phone").checked).toBe(false);
    await act(async () => confirmButton().click());
    expect(request).toHaveBeenCalledWith("/admin/config/flags/checkout_unverified_contact_phone", {
      method: "PATCH",
      body: JSON.stringify({ enabled: false }),
    });
  });

  it("cancel leaves the flag unchanged and sends no patch", async () => {
    await mount();
    await act(async () => toggle("checkout_unverified_contact_phone").click());
    expect(toggle("checkout_unverified_contact_phone").checked).toBe(false);
    await act(async () => cancelButton()!.click());
    expect(request.mock.calls.some((c) => String(c[0]).includes("/flags/"))).toBe(false);
    expect(toggle("checkout_unverified_contact_phone").checked).toBe(true);
  });

  it("shows an inline error when the patch fails", async () => {
    request.mockImplementation(async (path: string) => {
      if (path === "/admin/config/flags") return FLAGS;
      throw new Error("network");
    });
    await mount();
    await act(async () => toggle("clips").click());
    await act(async () => confirmButton().click());
    expect(document.body.querySelector('[data-testid="confirm-diff-error"]')?.textContent).toBe(
      "flags.saveError",
    );
    expect(toggle("clips").checked).toBe(true);
  });
});
