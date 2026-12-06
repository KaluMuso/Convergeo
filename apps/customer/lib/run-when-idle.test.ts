import { afterEach, describe, expect, it, vi } from "vitest";

import { runWhenIdle } from "./run-when-idle";

describe("runWhenIdle", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("runs the task via requestIdleCallback once the document is loaded", () => {
    const ric = vi.fn((cb: () => void) => {
      cb();
      return 1;
    });
    vi.stubGlobal("requestIdleCallback", ric);
    Object.defineProperty(window, "requestIdleCallback", { value: ric, configurable: true });
    const task = vi.fn();
    vi.spyOn(document, "readyState", "get").mockReturnValue("complete");
    runWhenIdle(task);
    expect(task).toHaveBeenCalledTimes(1);
  });

  it("waits for the load event when the document is still loading", () => {
    const ric = vi.fn((cb: () => void) => {
      cb();
      return 1;
    });
    Object.defineProperty(window, "requestIdleCallback", { value: ric, configurable: true });
    const task = vi.fn();
    vi.spyOn(document, "readyState", "get").mockReturnValue("loading");
    runWhenIdle(task);
    expect(task).not.toHaveBeenCalled();
    window.dispatchEvent(new Event("load"));
    expect(task).toHaveBeenCalledTimes(1);
  });

  it("does not run the task after cancel", () => {
    const task = vi.fn();
    vi.spyOn(document, "readyState", "get").mockReturnValue("loading");
    const cancel = runWhenIdle(task);
    cancel();
    window.dispatchEvent(new Event("load"));
    expect(task).not.toHaveBeenCalled();
  });
});
