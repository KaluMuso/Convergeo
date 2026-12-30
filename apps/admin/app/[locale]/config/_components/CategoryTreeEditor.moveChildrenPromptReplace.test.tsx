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

const ROOT_A = {
  id: "aaaa",
  name: "Electronics",
  slug: "electronics",
  path: "electronics",
  parent_id: null,
  position: 1,
  prohibited: false,
};

const CHILD_A = {
  id: "bbbb",
  name: "Phones",
  slug: "phones",
  path: "electronics/phones",
  parent_id: "aaaa",
  position: 1,
  prohibited: false,
};

const ROOT_B = {
  id: "dddd",
  name: "Fashion",
  slug: "fashion",
  path: "fashion",
  parent_id: null,
  position: 2,
  prohibited: false,
};

const CHILD_B = {
  id: "eeee",
  name: "Shoes",
  slug: "shoes",
  path: "fashion/shoes",
  parent_id: "dddd",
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
  request.mockImplementation(async (path: string, opts?: { body?: string; method?: string }) => {
    if (path.endsWith("/presentations")) return [];
    if (path === "/admin/config/categories") return [TOP, ROOT_A, CHILD_A, ROOT_B, CHILD_B];
    if (opts?.method === "PATCH") {
      return {};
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

function parentSelectForRootNamed(name: "Electronics" | "Fashion"): HTMLSelectElement {
  const labels = [...document.body.querySelectorAll("p.text-sm.font-medium.text-text")];
  const row = labels.find((el) => el.textContent === name)?.closest("li");
  expect(row).toBeTruthy();
  return row!.querySelector("select") as HTMLSelectElement;
}

async function confirmModal() {
  await act(async () => {
    (
      document.body.querySelector(
        '[data-testid="category-tree-confirm"] button',
      ) as HTMLButtonElement
    ).click();
    await Promise.resolve();
  });
}

describe("CategoryTreeEditor move-with-children prompt", () => {
  it("replaces a stale prompt when another subtree move is confirmed", async () => {
    await mount();
    const selectA = parentSelectForRootNamed("Electronics");
    selectA.value = TOP.id;
    await act(async () => {
      selectA.dispatchEvent(new Event("change", { bubbles: true }));
    });
    await confirmModal();
    expect(
      document.body.querySelector('[data-testid="category-move-children-prompt"]'),
    ).not.toBeNull();

    const selectB = parentSelectForRootNamed("Fashion");
    selectB.value = TOP.id;
    await act(async () => {
      selectB.dispatchEvent(new Event("change", { bubbles: true }));
    });
    await confirmModal();

    const prompt = document.body.querySelector('[data-testid="category-move-children-prompt"]');
    expect(prompt).not.toBeNull();
    expect(prompt!.closest("li")?.textContent).toContain("Fashion");

    await act(async () => {
      (prompt!.querySelector("button") as HTMLButtonElement).click();
      await Promise.resolve();
    });

    const patch = request.mock.calls.find(
      ([path, opts]) =>
        String(path).includes("/admin/config/categories/dddd") &&
        (opts as { method?: string })?.method === "PATCH",
    );
    expect(patch).toBeTruthy();
    const body = JSON.parse((patch![1] as { body: string }).body);
    expect(body).toEqual({ parent_id: TOP.id, move_children: true });
  });
});
