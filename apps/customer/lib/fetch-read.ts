/**
 * Read-only fetch with ONE automatic retry, for server-side page loads.
 *
 * Why: about once an hour Vercel's server fails to open a connection to the API
 * (`connect ETIMEDOUT`, or `ECONNRESET` before TLS is up), or reuses a held
 * connection that the server already closed (`UND_ERR_SOCKET`, "other side
 * closed"). Reads are safe to repeat, so trying again once usually succeeds.
 *
 * Hard limits (King, 25 Dec):
 *  - Only GET / HEAD requests without a body are ever retried. Anything else
 *    (payments, orders, anything that saves data) is sent exactly once.
 *  - Only a connection-level failure (a thrown network error with a known code)
 *    is retried. An HTTP response of any status (including 5xx) is returned as is.
 *    Reads are safe to repeat, so a reset after the request left is also retried.
 *  - A caller abort or timeout is never retried.
 *  - At most 2 attempts in total from this helper.
 */

import { logPageReadRetry, pageReadFirstErrorType, routeLabelFromRequest } from "./page-read-retry";

export const FETCH_READ_RETRY_DELAY_MS = 250;

const RETRYABLE_CODES = new Set([
  "ETIMEDOUT",
  "ECONNRESET",
  "ECONNREFUSED",
  "EAI_AGAIN",
  "ENOTFOUND",
  "EPIPE",
  "UND_ERR_CONNECT_TIMEOUT",
]);

// "other side closed": a held (keep-alive) connection that the API or a proxy had
// already closed. fetchRead repeats a read for it, but it is kept apart from
// isConnectionFailure because the same code is also thrown when the body is cut off
// after fetchRead returned, and then the page loaders' own single fallback must run.
const RETRY_ONLY_CODES = new Set(["UND_ERR_SOCKET"]);

// Errors thrown, and responses returned, after fetchRead already used its one retry. The page loaders use
// this to stop, so one page read never makes more than two attempts in total.
const afterRetry = new WeakSet<object>();

/** True when fetchRead already used its one connection retry (on the error or Response). */
export function hasUsedRetry(value: unknown): boolean {
  return typeof value === "object" && value !== null && afterRetry.has(value);
}

function methodOf(input: RequestInfo | URL, init?: RequestInit): string {
  const fromInit = init?.method;
  if (fromInit) return fromInit.toUpperCase();
  if (typeof Request !== "undefined" && input instanceof Request) return input.method.toUpperCase();
  return "GET";
}

function hasBody(input: RequestInfo | URL, init?: RequestInit): boolean {
  if (init?.body != null) return true;
  if (typeof Request !== "undefined" && input instanceof Request) return input.body != null;
  return false;
}

/** True only for "could not connect" style failures, never for aborts. */
export function isConnectionFailure(error: unknown): boolean {
  return matchesCodes(error, RETRYABLE_CODES);
}

function matchesCodes(error: unknown, codes: Set<string>): boolean {
  if (!(error instanceof Error)) return false;
  if (error.name === "AbortError" || error.name === "TimeoutError") return false;
  if (!(error instanceof TypeError)) return false;
  let cursor: unknown = error;
  for (let depth = 0; depth < 4 && cursor instanceof Error; depth += 1) {
    const code = (cursor as Error & { code?: unknown }).code;
    if (typeof code === "string" && codes.has(code)) return true;
    cursor = (cursor as Error & { cause?: unknown }).cause;
  }
  // A bare `TypeError: fetch failed` with no known code is NOT retried: it also
  // covers malformed responses and other failures that are not "could not connect".
  return false;
}

export function isRetryableRead(input: RequestInfo | URL, init?: RequestInit): boolean {
  const method = methodOf(input, init);
  return (method === "GET" || method === "HEAD") && !hasBody(input, init);
}

export async function fetchRead(
  input: RequestInfo | URL,
  init?: RequestInit,
  retryDelayMs: number = FETCH_READ_RETRY_DELAY_MS,
): Promise<Response> {
  if (!isRetryableRead(input, init)) {
    return fetch(input, init);
  }
  // Next.js deletes `init.next` from the object it is given, and for a repeat of
  // an identical GET without a signal it hands back the first (failed) promise.
  // So: copy init for the first attempt, and give the retry its own copy of the
  // original options plus `keepalive`, which Next's per-render dedupe never reuses.
  const retryInit: RequestInit = { ...init, keepalive: true };
  try {
    return await fetch(input, init ? { ...init } : init);
  } catch (error) {
    if (
      init?.signal?.aborted ||
      !(matchesCodes(error, RETRYABLE_CODES) || matchesCodes(error, RETRY_ONLY_CODES))
    ) {
      throw error;
    }
    const route = routeLabelFromRequest(input);
    const firstErrorType = pageReadFirstErrorType(error);
    await new Promise<void>((resolve) => setTimeout(resolve, retryDelayMs));
    if (init?.signal?.aborted) {
      throw error;
    }
    try {
      const retried = await fetch(input, retryInit);
      logPageReadRetry(route, firstErrorType, true);
      // A cut-off body is thrown later by response.json(), not by this call, so the
      // response is marked too: the caller can tell its failure came after the retry.
      if (typeof retried === "object" && retried !== null) afterRetry.add(retried);
      return retried;
    } catch (retryError) {
      logPageReadRetry(route, firstErrorType, false);
      if (typeof retryError === "object" && retryError !== null) afterRetry.add(retryError);
      throw retryError;
    }
  }
}
