// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CategoryTreeEditor } from "./CategoryTreeEditor";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const request = vi.fn();

vi.mock("next-intl", () => {
  const t = (key: string) => key;
  return { useTranslations: () => t };
});
vi.mock("./CategoryPresentationEditor", () => ({
  CategoryPresentationEditor: () => null,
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
    root!.render(<CategoryTreeEditor />);
    await Promise.resolve();
  });
}

beforeEach(() => {
  request.mockReset();
  request.mockImplementation(async (path: string) => {
    if (path.endsWith("/presentations")) return [];
    return [];
  });
});

afterEach(async () => {
  await act(async () => root?.unmount());
  document.body.innerHTML = "";
});

describe("CategoryTreeEditor empty catalogue", () => {
  it("shows an empty state instead of a blank panel", async () => {
    await mount();
    expect(document.body.querySelector("[data-testid='category-tree-empty']")).not.toBeNull();
  });
});
