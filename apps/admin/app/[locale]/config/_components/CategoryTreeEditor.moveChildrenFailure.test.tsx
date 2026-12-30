// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CategoryTreeEditor } from "./CategoryTreeEditor";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const request = vi.fn();
const t = (key: string, values?: Record<string, string>) =>
  values ? `${key}:${JSON.stringify(values)}` : key;
vi.mock("next-intl", () => ({
  useTranslations: () => t,
}));
vi.mock("@vergeo/ui/src/toast", () => ({ notify: { success: vi.fn() } }));
vi.mock("./CategoryPresentationEditor", () => ({ CategoryPresentationEditor: () => null }));
vi.mock("../../_components/ConfirmModal", () => ({
  ConfirmModal: ({
    open,
    onConfirm,
    confirmLabel,
  }: {
    open: boolean;
    onConfirm: () => Promise<boolean | void>;
    confirmLabel: string;
  }) =>
    open ? (
      <div data-testid="category-tree-confirm">
        <button type="button" onClick={() => void onConfirm()}>
          {confirmLabel}
        </button>
      </div>
    ) : null,
}));
vi.mock("./api", () => ({
  configApi: { request: (...args: unknown[]) => request(...args) },
}));

let root: Root | undefined;

const ROOT = {
  id: "aaaa",
  name: "Electronics",
  slug: "electronics",
  path: "electronics",
  parent_id: null,
  position: 1,
  prohibited: false,
};

const CHILD = {
  id: "bbbb",
  name: "Phones",
  slug: "phones",
  path: "electronics/phones",
  parent_id: "aaaa",
  position: 1,
  prohibited: false,
};

const TOP = {
  id: "cccc",
  name: "Home",
  slug: "home",
  path: "home",
  parent_id: null,
  position: 0,
  prohibited: false,
};

beforeEach(() => {
  request.mockReset();
  request.mockImplementation(async (path: string, opts?: { method?: string }) => {
    if (path.endsWith("/presentations")) return [];
    if (path === "/admin/config/categories") return [TOP, ROOT, CHILD];
    if (opts?.method === "PATCH") {
      throw new Error("save failed");
    }
    return {};
  });
});

afterEach(async () => {
  await act(async () => root?.unmount());
  document.body.innerHTML = "";
});

async function mount() {
  const host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  await act(async () => {
    root!.render(<CategoryTreeEditor />);
    await Promise.resolve();
  });
}

describe("CategoryTreeEditor move with subcategories save failure", () => {
  it("shows a page notice with retry when move-with-children PATCH fails", async () => {
    await mount();
    const selects = document.body.querySelectorAll("select");
    const rootSelect = selects[1] as HTMLSelectElement;
    expect(rootSelect.value).toBe("");
    rootSelect.value = TOP.id;
    await act(async () => {
      rootSelect.dispatchEvent(new Event("change", { bubbles: true }));
    });
    await act(async () => {
      (
        document.body.querySelector(
          '[data-testid="category-tree-confirm"] button',
        ) as HTMLButtonElement
      ).click();
      await Promise.resolve();
    });
    const moveBtn = document.body.querySelector(
      '[data-testid="category-move-children-prompt"] button',
    ) as HTMLButtonElement;
    expect(moveBtn).toBeTruthy();
    await act(async () => {
      moveBtn.click();
      await Promise.resolve();
    });
    const notice = document.body.querySelector('[data-testid="category-tree-save-notice"]');
    expect(notice?.textContent).toContain("categories.saveFailed");
    const retry = notice?.querySelector("button");
    expect(retry?.textContent).toBe("common.retry");
    expect(document.body.querySelector('[data-testid="category-tree-confirm"]')).toBeNull();
  });
});
