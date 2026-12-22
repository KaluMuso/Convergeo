// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DisputeSlaBadge } from "./DisputeSlaBadge";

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

describe("DisputeSlaBadge", () => {
  it("renders unknown SLA values as neutral chips", async () => {
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    await act(async () => root!.render(<DisputeSlaBadge badge="unexpected" />));
    const chip = host.querySelector('[data-testid="status-chip-neutral"]');
    expect(chip?.textContent).toBe("unknown");
  });
});
