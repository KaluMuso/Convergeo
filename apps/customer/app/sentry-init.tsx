"use client";

import { useEffect } from "react";

import { runWhenIdle } from "../lib/run-when-idle";
import { initClientSentry } from "../sentry.client.config";

/**
 * Lazy Sentry loader (M16-P06). Renders nothing. After load + idle it dynamically
 * `import()`s `@sentry/nextjs` — landing the SDK in an ASYNC chunk, never in a route's
 * first-load JS manifest — and only when `NEXT_PUBLIC_SENTRY_DSN` is set (so dev/CI and
 * DSN-less deploys pay zero bytes and make zero network calls). Keeps customer routes
 * within the ≤150 KB gz budget (CLAUDE.md #7).
 */
export function SentryInit() {
  useEffect(() => {
    if (!process.env.NEXT_PUBLIC_SENTRY_DSN) return;
    // After `load` + idle: the ~200 KB SDK would otherwise evaluate inside the hydration
    // window and show up as a long task (Lighthouse TBT).
    return runWhenIdle(() => {
      void import("@sentry/nextjs").then((Sentry) => {
        initClientSentry(Sentry);
      });
    });
  }, []);
  return null;
}
