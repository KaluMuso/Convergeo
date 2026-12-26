// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useOwnPageLoad } from "./use-own-page-load";

const reload = vi.fn();

function Page() {
  useOwnPageLoad();
  return null;
}

function openAt(path: string, loaded: string, online = true) {
  vi.stubGlobal("location", { href: `https://shop.test${path}`, pathname: path, reload });
  vi.stubGlobal("navigator", { onLine: online });
  vi.stubGlobal("performance", {
    now: () => 0,
    getEntriesByType: () => [{ name: `https://shop.test${loaded}` }],
  });
  render(<Page />);
}

beforeEach(() => reload.mockReset());
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("scanner page load", () => {
  it("loads the page itself when it was reached from sign-in", () => {
    openAt("/en/events/e/scan", "/en/login?next=%2Fen%2Fevents%2Fe%2Fscan");
    expect(reload).toHaveBeenCalledOnce();
  });

  it("does nothing when this page was the one loaded", () => {
    openAt("/en/events/e/scan", "/en/events/e/scan?from=link");
    expect(reload).not.toHaveBeenCalled();
  });

  it("never reloads without a connection", () => {
    openAt("/en/events/e/scan", "/en/login", false);
    expect(reload).not.toHaveBeenCalled();
  });
});
