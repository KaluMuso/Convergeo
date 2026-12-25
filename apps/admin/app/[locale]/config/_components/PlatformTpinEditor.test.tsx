// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PlatformTpinEditor } from "./PlatformTpinEditor";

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
let container: HTMLDivElement | undefined;

async function mount() {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => {
    root!.render(<PlatformTpinEditor />);
    await Promise.resolve();
  });
}

const inputs = () => Array.from(document.body.querySelectorAll("input")) as HTMLInputElement[];

async function type(input: HTMLInputElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
  await act(async () => {
    setter.call(input, value);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

const submit = () => document.body.querySelector('button[type="submit"]') as HTMLButtonElement;

beforeEach(() => {
  request.mockReset();
  request.mockImplementation(async (_path: string, init?: { body?: string }) =>
    init?.body ? { tpin: JSON.parse(init.body).tpin } : { tpin: null },
  );
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  document.body.innerHTML = "";
});

describe("PlatformTpinEditor", () => {
  it("shows skeleton loading until the current TPIN loads", async () => {
    request.mockImplementation(() => new Promise(() => {}));
    await mount();
    expect(document.body.querySelector("[data-testid='admin-loading']")).toBeTruthy();
  });

  it("saves a valid 10-digit TPIN with a reason", async () => {
    await mount();
    const [tpin, reason] = inputs();
    await type(tpin!, "1002 003004");
    await type(reason!, "ZRA registration");
    await act(async () => submit().click());
    expect(request).toHaveBeenLastCalledWith("/admin/config/platform-tpin", {
      method: "PUT",
      body: JSON.stringify({ tpin: "1002003004", reason: "ZRA registration" }),
    });
  });

  it("rejects a short TPIN without calling the API", async () => {
    await mount();
    const [tpin, reason] = inputs();
    await type(tpin!, "12345");
    await type(reason!, "typo test");
    await act(async () => submit().click());
    expect(document.body.querySelector('[role="alert"]')?.textContent).toBe("platformTpin.invalid");
    expect(request).toHaveBeenCalledTimes(1);
  });

  it("needs a reason", async () => {
    await mount();
    const [tpin] = inputs();
    await type(tpin!, "1002003004");
    await act(async () => submit().click());
    expect(document.body.querySelector('[role="alert"]')?.textContent).toBe(
      "platformTpin.reasonRequired",
    );
    expect(request).toHaveBeenCalledTimes(1);
  });
});
