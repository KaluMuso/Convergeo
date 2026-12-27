// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ReturnPhotos } from "./ReturnPhotos";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });

const request = vi.hoisted(() => vi.fn());
vi.mock("next-intl", () => ({ useTranslations: () => (key: string) => key }));
vi.mock("../../_components/api", () => ({ ordersApi: { request } }));

let root: Root;
let container: HTMLDivElement;

async function mount(count: number) {
  await act(async () => root.render(<ReturnPhotos returnId="r-1" count={count} />));
}

beforeEach(() => {
  request.mockReset();
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(async () => {
  await act(async () => root.unmount());
  container.remove();
});

describe("ReturnPhotos", () => {
  it("fetches the photos only when asked, and marks one that cannot be opened", async () => {
    request.mockResolvedValue({
      photos: [
        { path: "a.jpg", signed_url: "https://files.example/a" },
        { path: "b.jpg", signed_url: null },
      ],
    });
    await mount(2);
    expect(request).not.toHaveBeenCalled();
    await act(async () => container.querySelector("button")!.click());
    expect(request).toHaveBeenCalledWith("/admin/boards/returns/r-1/photos");
    expect(container.querySelectorAll("img")).toHaveLength(1);
    expect(container.textContent).toContain("unavailable");
  });

  it("says when there are none, or when they fail to load", async () => {
    await mount(0);
    expect(container.textContent).toBe("none");
    request.mockRejectedValue(new Error("network"));
    await mount(1);
    await act(async () => container.querySelector("button")!.click());
    expect(container.querySelector('[role="alert"]')?.textContent).toBe("error");
  });
});
