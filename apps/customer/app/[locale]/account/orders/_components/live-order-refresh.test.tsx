// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const refresh = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));

import { LIVE_ORDER_POLL_MS, LiveOrderRefresh } from "./live-order-refresh";

beforeEach(() => {
  vi.useFakeTimers();
  refresh.mockClear();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("LiveOrderRefresh", () => {
  it("refreshes an in-flight order on the poll interval", async () => {
    render(<LiveOrderRefresh status="ready" />);
    await vi.advanceTimersByTimeAsync(LIVE_ORDER_POLL_MS + 100);
    expect(refresh).toHaveBeenCalledTimes(1);
  });

  it("stops polling once the order is finished", async () => {
    render(<LiveOrderRefresh status="completed" />);
    await vi.advanceTimersByTimeAsync(LIVE_ORDER_POLL_MS * 3);
    expect(refresh).not.toHaveBeenCalled();
  });
});
