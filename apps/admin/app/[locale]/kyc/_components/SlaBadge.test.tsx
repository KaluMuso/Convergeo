// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SlaBadge } from "./SlaBadge";

import type { Root } from "react-dom/client";

vi.mock("next-intl", () => ({
  useTranslations: () => (key: string) => key,
}));

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

let root: Root | undefined;
let host: HTMLDivElement | undefined;

afterEach(async () => {
  await act(async () => root?.unmount());
  host?.remove();
});

describe("SlaBadge", () => {
  it("renders StatusChip with mapped SLA tones", async () => {
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    await act(async () => root!.render(<SlaBadge badge="overdue" />));
    const chip = host.querySelector('[data-testid="status-chip-danger"]');
    expect(chip?.textContent).toBe("overdue");
  });

  it("renders unknown SLA values as neutral chips", async () => {
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    await act(async () => root!.render(<SlaBadge badge="mystery" />));
    const chip = host.querySelector('[data-testid="status-chip-neutral"]');
    expect(chip?.textContent).toBe("unknown");
  });
});
