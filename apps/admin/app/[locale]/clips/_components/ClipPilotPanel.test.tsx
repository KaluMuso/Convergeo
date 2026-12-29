// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ClipPilotPanel } from "./ClipPilotPanel";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const pilot = vi.fn();

vi.mock("next-intl", () => {
  const t = (key: string) => key;
  return { useTranslations: () => t };
});
vi.mock("./api", () => ({
  adminClipsApi: {
    pilot: () => pilot(),
    addPilotVendor: vi.fn(),
    removePilotVendor: vi.fn(),
  },
}));

let root: Root | undefined;

async function mount() {
  const host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  await act(async () => {
    root!.render(<ClipPilotPanel />);
    await Promise.resolve();
  });
  await act(async () => {
    await Promise.resolve();
  });
}

beforeEach(() => {
  pilot.mockReset();
});

afterEach(async () => {
  await act(async () => root?.unmount());
  document.body.innerHTML = "";
});

describe("ClipPilotPanel", () => {
  it("shows try again when the pilot list cannot be loaded", async () => {
    pilot.mockRejectedValue(new Error("network"));
    await mount();
    expect(document.body.querySelector("[data-testid='admin-load-error']")).not.toBeNull();
    expect(document.body.textContent).toContain("loadFailed");
  });
});
