/**
 * Server-side logging and cache opt-out when a page's read retries or finally fails.
 * No query strings, tokens, or personal data in log fields.
 */

import { unstable_noStore as noStore } from "next/cache";

export function routeLabelFromRequest(input: RequestInfo | URL): string {
  const href = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
  try {
    return new URL(href).pathname || "/";
  } catch {
    const pathOnly = href.split("?")[0]?.split("#")[0];
    return pathOnly && pathOnly.length > 0 ? pathOnly : "/unknown";
  }
}

export function routeLabelFromUrl(url: string): string {
  return routeLabelFromRequest(url);
}

/** Connection / timeout label for logs — never message text or URLs with query. */
export function pageReadFirstErrorType(error: unknown): string {
  if (error instanceof DOMException && error.name === "TimeoutError") {
    return "TimeoutError";
  }
  if (error instanceof Error && (error.name === "AbortError" || error.name === "TimeoutError")) {
    return error.name;
  }
  let cursor: unknown = error;
  for (let depth = 0; depth < 4 && cursor instanceof Error; depth += 1) {
    const code = (cursor as Error & { code?: unknown }).code;
    if (typeof code === "string" && code.length > 0) {
      return code;
    }
    cursor = (cursor as Error & { cause?: unknown }).cause;
  }
  if (error instanceof TypeError) {
    return "TypeError";
  }
  if (error instanceof Error) {
    return error.name || "Error";
  }
  return "unknown";
}

function isServerSidePageRead(): boolean {
  if (process.env.VITEST === "true") {
    return true;
  }
  return typeof window === "undefined";
}

export function logPageReadRetry(route: string, firstErrorType: string, recovered: boolean): void {
  if (!isServerSidePageRead()) {
    return;
  }
  console.log(
    `[customer page-read] route=${route} firstError=${firstErrorType} recovered=${recovered ? "true" : "false"}`,
  );
}

/** Opt the current server render out of static/ISR caching after a failed read. */
export function preventCachingFailedRead(): void {
  if (!isServerSidePageRead()) {
    return;
  }
  noStore();
}
