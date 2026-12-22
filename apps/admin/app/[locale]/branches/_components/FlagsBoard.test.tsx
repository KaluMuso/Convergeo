// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { FlagsBoard } from "./FlagsBoard";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const request = vi.fn();

vi.mock("next-intl", () => {
  const t = (key: string) => key;
  return { useTranslations: () => t };
});
vi.mock("./api", () => ({
  branchesApi: { request: (...args: unknown[]) => request(...args) },
}));
vi.mock("./FlagList", () => ({
  FlagList: ({ flags }: { flags: unknown[] }) => (
    <div data-testid="flag-list-stub">{flags.length}</div>
  ),
}));

let root: Root | undefined;
let container: HTMLDivElement | undefined;

async function mount() {
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
  await act(async () => {
    root!.render(<FlagsBoard />);
    await Promise.resolve();
  });
}

beforeEach(() => {
  request.mockReset();
  request.mockResolvedValue([]);
});

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
  document.body.innerHTML = "";
});

describe("FlagsBoard", () => {
  it("labels the status filter for assistive tech and uses a tap-sized control", async () => {
    await mount();
    const select = document.body.querySelector("#branch-flags-status") as HTMLSelectElement | null;
    expect(select).not.toBeNull();
    expect(select?.getAttribute("aria-label")).toBe("queue.filter");
    expect(select?.className).toContain("min-h-11");
    expect(document.body.querySelector("[data-testid='branch-flags-board']")?.className).toContain(
      "min-w-0",
    );
  });
});
