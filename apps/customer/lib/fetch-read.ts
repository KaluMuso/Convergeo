/**
 * Read-only fetch with ONE automatic retry, for server-side page loads.
 *
 * Why: about once an hour Vercel's server fails to open a connection to the API
 * (`connect ETIMEDOUT`, or `ECONNRESET` before TLS is up). The request never
 * reached the API, so trying again once is safe and usually succeeds.
 *
 * Hard limits (King, 25 Dec):
 *  - Only GET / HEAD requests without a body are ever retried. Anything else
 *    (payments, orders, anything that saves data) is sent exactly once.
 *  - Only a connection-level failure is retried. An HTTP response of any status
 *    (including 5xx) is returned as is; the API may already have seen the call.
 *  - A caller abort or timeout is never retried.
 *  - At most 2 attempts in total.
 */

export const FETCH_READ_RETRY_DELAY_MS = 250;

const RETRYABLE_CODES = new Set([
  "ETIMEDOUT",
  "ECONNRESET",
  "ECONNREFUSED",
  "EAI_AGAIN",
  "ENOTFOUND",
  "EPIPE",
  "UND_ERR_CONNECT_TIMEOUT",
  "UND_ERR_SOCKET",
]);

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
  if (!(error instanceof Error)) return false;
  if (error.name === "AbortError" || error.name === "TimeoutError") return false;
  if (!(error instanceof TypeError)) return false;
  let cursor: unknown = error;
  for (let depth = 0; depth < 4 && cursor instanceof Error; depth += 1) {
    const code = (cursor as Error & { code?: unknown }).code;
    if (typeof code === "string" && RETRYABLE_CODES.has(code)) return true;
    cursor = (cursor as Error & { cause?: unknown }).cause;
  }
  // Node's undici reports a bare `TypeError: fetch failed` when it cannot connect.
  return error.message === "fetch failed";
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
  try {
    return await fetch(input, init);
  } catch (error) {
    if (init?.signal?.aborted || !isConnectionFailure(error)) {
      throw error;
    }
    await new Promise<void>((resolve) => setTimeout(resolve, retryDelayMs));
    if (init?.signal?.aborted) {
      throw error;
    }
    return fetch(input, init);
  }
}
