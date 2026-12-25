import type { Instrumentation } from "next";

/** Server Sentry bootstrap for vendor (see customer/instrumentation.ts). */
export async function register(): Promise<void> {
  if (process.env.NEXT_RUNTIME !== "nodejs") return;

  const dsn = process.env.SENTRY_DSN || process.env.NEXT_PUBLIC_SENTRY_DSN;
  if (!dsn) return;

  const Sentry = await import("@sentry/nextjs");
  const { resolveEnvironment, resolveReleaseSha, scrubOrDrop, bareEvent, bareBreadcrumb } =
    await import("@vergeo/observability");
  const release = resolveReleaseSha();

  Sentry.init({
    dsn,
    environment: resolveEnvironment(),
    release,
    sendDefaultPii: false,
    tracesSampleRate: 0,
    initialScope: {
      tags: {
        application: "vendor",
        runtime: "nodejs",
        ...(release ? { release_sha: release } : {}),
      },
    },
    beforeSend: (event) => scrubOrDrop(bareEvent(event)),
    // Traces are off (sample rate 0); drop any the SDK still starts.
    beforeSendTransaction: () => null,
    beforeBreadcrumb: (crumb) => scrubOrDrop(bareBreadcrumb(crumb)),
  });
}

/**
 * Errors thrown while Next renders a page or runs a route handler are caught by Next
 * itself, so `register()` alone never reports them.
 */
export const onRequestError: Instrumentation.onRequestError = async (error, request, context) => {
  if (process.env.NEXT_RUNTIME !== "nodejs") return;
  if (!(process.env.SENTRY_DSN || process.env.NEXT_PUBLIC_SENTRY_DSN)) return;

  const Sentry = await import("@sentry/nextjs");
  const { bareRequest } = await import("@vergeo/observability");
  Sentry.captureRequestError(error, bareRequest(request), context);
};
