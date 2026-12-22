// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { BusyModeEditor } from "./BusyModeEditor";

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
    root!.render(<BusyModeEditor />);
    await Promise.resolve();
  });
}

beforeEach(() => {
  request.mockReset();
  request.mockResolvedValue({ level: 1 });
});

afterEach(async () => {
  await act(async () => root?.unmount());
  document.body.innerHTML = "";
});

describe("BusyModeEditor", () => {
  it("renders radio choices with accessible labels and apply control", async () => {
    await mount();
    const editor = document.body.querySelector("[data-testid='busy-mode-editor']");
    expect(editor?.className).toContain("min-w-0");
    const radios = document.body.querySelectorAll('input[type="radio"]');
    expect(radios.length).toBe(5);
    expect(radios[0]?.getAttribute("aria-label")).toBeTruthy();
    const apply = Array.from(document.body.querySelectorAll("button")).find((button) =>
      button.textContent?.includes("busyMode.apply"),
    );
    expect(apply?.className).toContain("min-h-11");
  });
});
