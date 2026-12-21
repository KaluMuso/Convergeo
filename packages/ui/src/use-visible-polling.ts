"use client";

import { useEffect, useRef } from "react";

/**
 * Call `tick` every `intervalMs` while the tab is visible (and `enabled`).
 * Pauses when hidden, and fires one catch-up tick when the tab becomes visible
 * again, so a phone left in a pocket makes no requests. A tick that is still in
 * flight is never overlapped. `tick` may change between renders without
 * restarting the timer.
 */
export function useVisiblePolling(
  tick: () => void | Promise<void>,
  intervalMs: number,
  enabled = true,
): void {
  const tickRef = useRef(tick);
  useEffect(() => {
    tickRef.current = tick;
  }, [tick]);

  useEffect(() => {
    if (!enabled || typeof document === "undefined") return undefined;
    let inFlight = false;
    const run = async () => {
      if (inFlight || document.visibilityState === "hidden") return;
      inFlight = true;
      try {
        await tickRef.current();
      } catch {
        // A failed poll is retried on the next tick.
      } finally {
        inFlight = false;
      }
    };
    const id = setInterval(() => void run(), intervalMs);
    const onVisible = () => {
      if (document.visibilityState === "visible") void run();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearInterval(id);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [intervalMs, enabled]);
}
