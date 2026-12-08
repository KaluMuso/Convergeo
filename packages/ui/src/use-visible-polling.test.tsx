// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useVisiblePolling } from "./use-visible-polling";

function Probe({ tick, enabled = true }: { tick: () => void; enabled?: boolean }) {
  useVisiblePolling(tick, 1000, enabled);
  return null;
}

function setVisibility(state: "visible" | "hidden") {
  Object.defineProperty(document, "visibilityState", { value: state, configurable: true });
}

beforeEach(() => {
  vi.useFakeTimers();
  setVisibility("visible");
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("useVisiblePolling", () => {
  it("ticks on the interval while visible", async () => {
    const tick = vi.fn();
    render(<Probe tick={tick} />);
    await vi.advanceTimersByTimeAsync(3100);
    expect(tick).toHaveBeenCalledTimes(3);
  });

  it("does not tick while hidden, and catches up when visible again", async () => {
    const tick = vi.fn();
    render(<Probe tick={tick} />);
    setVisibility("hidden");
    await vi.advanceTimersByTimeAsync(5000);
    expect(tick).not.toHaveBeenCalled();
    setVisibility("visible");
    document.dispatchEvent(new Event("visibilitychange"));
    await vi.advanceTimersByTimeAsync(0);
    expect(tick).toHaveBeenCalledTimes(1);
  });

  it("does nothing when disabled", async () => {
    const tick = vi.fn();
    render(<Probe tick={tick} enabled={false} />);
    await vi.advanceTimersByTimeAsync(5000);
    expect(tick).not.toHaveBeenCalled();
  });
});
