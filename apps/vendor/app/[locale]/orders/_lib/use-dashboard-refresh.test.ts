import { renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { HOME_DASHBOARD_POLL_MS, useDashboardRefresh } from "./use-dashboard-refresh";

import type { VendorDashboard } from "../_components/orders-queue-client";

function dashboard(needsAction: number): VendorDashboard {
  return {
    takings_ngwee: 0,
    takings_date: "2026-12-15",
    needs_action: [],
    queue_counts: {
      all: needsAction,
      needs_action: needsAction,
      placed: needsAction,
    },
  };
}

describe("useDashboardRefresh (#1576)", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("picks up an order that arrives while Home stays open", async () => {
    const getDashboard = vi.fn().mockResolvedValueOnce(dashboard(1));
    const onData = vi.fn();
    renderHook(() => useDashboardRefresh({ getDashboard }, onData, true));

    expect(onData).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(HOME_DASHBOARD_POLL_MS);

    expect(onData).toHaveBeenCalledTimes(1);
    expect(onData.mock.calls[0]?.[0].queue_counts.needs_action).toBe(1);
  });

  it("keeps the last good data when a poll fails, then recovers", async () => {
    const getDashboard = vi
      .fn()
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce(dashboard(2));
    const onData = vi.fn();
    renderHook(() => useDashboardRefresh({ getDashboard }, onData, true));

    await vi.advanceTimersByTimeAsync(HOME_DASHBOARD_POLL_MS);
    expect(onData).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(HOME_DASHBOARD_POLL_MS);
    expect(onData).toHaveBeenCalledTimes(1);
  });

  it("does not poll without a session", async () => {
    const getDashboard = vi.fn().mockResolvedValue(dashboard(1));
    renderHook(() => useDashboardRefresh({ getDashboard }, vi.fn(), false));
    await vi.advanceTimersByTimeAsync(HOME_DASHBOARD_POLL_MS * 3);
    expect(getDashboard).not.toHaveBeenCalled();
  });
});
