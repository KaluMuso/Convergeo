// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PlatformEditor } from "./PlatformEditor";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const request = vi.fn();

vi.mock("next-intl", () => {
  const t = (key: string) => key;
  return { useTranslations: () => t };
});
vi.mock("@vergeo/ui/src/toast", () => ({ emitToastKey: vi.fn() }));
vi.mock("./ConfirmDiffDialog", () => ({
  ConfirmDiffDialog: () => null,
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
    root!.render(<PlatformEditor />);
    await Promise.resolve();
  });
}

beforeEach(() => {
  request.mockReset();
  request.mockResolvedValue([{ key: "cod_cap_ngwee", value: 50000, description: "COD cap" }]);
});

afterEach(async () => {
  await act(async () => root?.unmount());
  document.body.innerHTML = "";
});

describe("PlatformEditor", () => {
  it("associates numeric inputs with visible labels for screen readers", async () => {
    await mount();
    const input = document.body.querySelector("#platform-cod_cap_ngwee") as HTMLInputElement;
    expect(input).not.toBeNull();
    expect(input.getAttribute("aria-label")).toBe("platform.codCap");
    expect(document.body.querySelector("[data-testid='platform-editor']")?.className).toContain(
      "min-w-0",
    );
  });
});
