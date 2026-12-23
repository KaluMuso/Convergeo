// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ExtrasCatalogueEditor } from "./ExtrasCatalogueEditor";

import type { AdminExtra } from "./api";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const request = vi.fn();

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string) => key,
}));
vi.mock("./api", () => ({
  extrasApi: { request: (...args: unknown[]) => request(...args) },
}));

const extra: AdminExtra = {
  key: "store-design",
  name: "Store design",
  description: "Help",
  pricing: "fixed",
  price_ngwee: 50000,
  price_max_ngwee: null,
  unit: "one_off",
  active: true,
  price_is_placeholder: false,
  position: 0,
};

let root: Root | undefined;
let container: HTMLDivElement | undefined;

async function mount() {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => {
    root!.render(<ExtrasCatalogueEditor />);
    await Promise.resolve();
  });
}

beforeEach(() => {
  request.mockReset();
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  document.body.innerHTML = "";
});

describe("ExtrasCatalogueEditor", () => {
  it("shows empty state when the catalogue has no rows", async () => {
    request.mockResolvedValue([]);
    await mount();
    await act(async () => {
      await Promise.resolve();
    });
    expect(document.body.querySelector("[data-testid='admin-empty']")).toBeTruthy();
    expect(document.body.textContent).toContain("catalogue.emptyTitle");
  });

  it("lists extras when data loads", async () => {
    request.mockResolvedValue([extra]);
    await mount();
    await act(async () => {
      await Promise.resolve();
    });
    expect(document.body.querySelector("[data-testid='extras-catalogue-list']")).toBeTruthy();
    expect(document.body.querySelector("[data-testid='extra-editor-store-design']")).toBeTruthy();
  });
});
