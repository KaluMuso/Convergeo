/**
 * Small resilient JSON fetch for discovery SSR paths (home rails, category/PLP
 * listings, popular searches, clips feed/detail — see the callsite audit in
 * PR-E's description). One automatic retry on network failure, internal
 * per-attempt timeout, or 5xx; 4xx and caller cancellation never retry; no
 * silent success.
 */

/**
 * Per-attempt timeout, evidence-based (not old PR #658's un-justified 4000ms):
 * these are server-side SSR fetches from Vercel to the FastAPI backend, and
 * contribute directly to TTFB inside the CLAUDE.md LCP budget (≤2.5s,
 * Fast-3G/360px) — a single attempt must never come close to consuming that
 * whole budget on its own. D22 (docs/plan/00-decisions.md) targets Postgres
 * FTS at ≤150ms p95, so a healthy backend response is expected in the tens-
 * to-low-hundreds-of-milliseconds range; 2000ms leaves generous headroom
 * over that for real tail latency while keeping the worst case (one retry:
 * ~2*timeoutMs + retryDelayMs ≈ 4.25s) well under double the old blind
 * 4000ms-per-attempt choice, so a degraded backend fails fast enough for a
 * callsite's try/catch to fall back to its empty state instead of hanging.
 */
import { fetchRead, hasUsedRetry } from "./fetch-read";
import { logPageReadRetry, pageReadFirstErrorType, routeLabelFromUrl } from "./page-read-retry";

export const DEFAULT_FETCH_TIMEOUT_MS = 2_000;

export type FetchJsonOptions = RequestInit & {
  retries?: number;
  retryDelayMs?: number;
  /** Bounded timeout for EACH attempt (not the retries combined). 0 disables it. */
  timeoutMs?: number;
  /** Next.js fetch cache hint (SSR discovery paths). */
  next?: { revalidate?: number | false; tags?: string[] };
};

/**
 * Carries the HTTP status explicitly so retry classification never depends on
 * parsing `error.message` (old PR #658 matched `/^HTTP 4\d\d /` against the
 * message — fragile, and English-locale-coupled).
 */
export class FetchHttpError extends Error {
  readonly status: number;

  constructor(status: number, url: string) {
    super(`HTTP ${status} for ${url}`);
    this.name = "FetchHttpError";
    this.status = status;
  }
}

/**
 * Retry backoff delay that observes the CALLER's AbortSignal (never the
 * per-attempt timeout signal — that one governs a single `fetch()` call, not
 * the gap between attempts). Without this, a caller cancelling mid-backoff
 * would not be noticed until the delay finished and the next `fetch()`
 * attempt started — the exact PR-E review gap this fixes.
 */
function sleepWithSignal(ms: number, signal?: AbortSignal | null): Promise<void> {
  if (signal?.aborted) {
    return Promise.reject(signal.reason);
  }
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    function onAbort(): void {
      clearTimeout(timer);
      reject(signal!.reason);
    }
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

/**
 * Duck-typed, not `instanceof Error`: an abort reason can be a `DOMException`
 * constructed in a different realm than this module's ambient `Error` (e.g.
 * a runtime's own AbortController/fetch implementation) — `instanceof`
 * across realms is unreliable even though `.message`/`.name` are present.
 */
function looksLikeError(value: unknown): value is Error {
  return (
    typeof value === "object" && value !== null && typeof (value as Error).message === "string"
  );
}

/**
 * `AbortSignal.any` where available; otherwise a manual composition.
 *
 * `AbortSignal.any` is missing on Chrome/WebView < 116 and Safari < 17.4 — still
 * common on low-end Android in Zambia. Calling it unguarded threw a TypeError
 * BEFORE the request was made, so every client-side fetch that passed a signal
 * (e.g. the home "Popular now" infinite scroll) failed with a generic error.
 */
export function composeSignals(signals: AbortSignal[]): {
  signal: AbortSignal;
  dispose: () => void;
} {
  if (typeof AbortSignal.any === "function") {
    return { signal: AbortSignal.any(signals), dispose: () => {} };
  }
  const controller = new AbortController();
  const listeners: Array<[AbortSignal, () => void]> = [];
  const dispose = () => {
    for (const [source, listener] of listeners) {
      source.removeEventListener("abort", listener);
    }
    listeners.length = 0;
  };
  for (const source of signals) {
    if (source.aborted) {
      controller.abort(source.reason);
      break;
    }
    const listener = () => controller.abort(source.reason);
    source.addEventListener("abort", listener, { once: true });
    listeners.push([source, listener]);
  }
  return { signal: controller.signal, dispose };
}

export async function fetchJson<T>(url: string, options: FetchJsonOptions = {}): Promise<T> {
  const {
    retries = 1,
    retryDelayMs = 250,
    timeoutMs = DEFAULT_FETCH_TIMEOUT_MS,
    signal: callerSignal,
    ...init
  } = options;

  let attempt = 0;
  let lastError: unknown;
  let lastResponse: Response | undefined;
  /** Set when this request retries; fetchRead logs its own connection retries. */
  let firstRetryErrorType: string | undefined;

  while (attempt <= retries) {
    // Fresh per-attempt timeout controller — a timeout budget covering ALL
    // retries combined would let one slow attempt eat the next attempt's
    // allowance; each attempt gets its own full `timeoutMs`.
    const timeoutController = timeoutMs > 0 ? new AbortController() : null;
    const timeoutHandle =
      timeoutController === null
        ? null
        : setTimeout(
            () => timeoutController.abort(new DOMException("Attempt timed out", "TimeoutError")),
            timeoutMs,
          );
    // AbortSignal.any composes fresh per attempt — no listener accumulation
    // across retries, and nothing to manually remove on cleanup.
    const signals = [callerSignal, timeoutController?.signal].filter(
      (signal): signal is AbortSignal => signal != null,
    );
    const composed = signals.length > 0 ? composeSignals(signals) : null;
    const attemptSignal = composed?.signal;

    let response: Response | undefined;
    try {
      // Connection retry lives in fetchRead on the first attempt only so a 5xx
      // or timeout retry cannot stack a second fetchRead pass (max two fetches).
      const request = attempt === 0 ? fetchRead : fetch;
      response = await request(url, {
        ...init,
        signal: attemptSignal,
        headers: {
          Accept: "application/json",
          ...(init.headers ?? {}),
        },
      });

      if (!response.ok) {
        if (response.status >= 500 && attempt < retries && !hasUsedRetry(response)) {
          // This attempt already produced a response — its own timeout must
          // not keep running through the backoff delay that follows.
          if (timeoutHandle !== null) {
            clearTimeout(timeoutHandle);
          }
          if (firstRetryErrorType === undefined) {
            firstRetryErrorType = `http_${response.status}`;
          }
          attempt += 1;
          // Rejects promptly (caught below) if the caller aborts mid-backoff
          // — never starts a further attempt.
          await sleepWithSignal(retryDelayMs * attempt, callerSignal);
          continue;
        }
        if (response.status >= 500 && firstRetryErrorType !== undefined) {
          logPageReadRetry(routeLabelFromUrl(url), firstRetryErrorType, false);
        }
        throw new FetchHttpError(response.status, url);
      }

      const data = (await response.json()) as T;
      if (firstRetryErrorType !== undefined) {
        logPageReadRetry(routeLabelFromUrl(url), firstRetryErrorType, true);
      }
      return data;
    } catch (error) {
      if (error instanceof FetchHttpError) {
        // Deterministic HTTP error — never retry, regardless of budget.
        throw error;
      }
      if (callerSignal?.aborted) {
        // Explicit caller cancellation — propagate promptly, never retry.
        // Distinct from an internal per-attempt timeout, which HAS NOT
        // aborted the caller's own signal and so falls through to retry.
        throw error;
      }
      lastError = error;
      if (response !== undefined) {
        lastResponse = response;
      }
      // fetchRead already retried (including a body read on the retried response);
      // never a third attempt from fetchJson.
      if (hasUsedRetry(error) || hasUsedRetry(response)) {
        break;
      }
      if (firstRetryErrorType === undefined) {
        firstRetryErrorType = pageReadFirstErrorType(error);
      }
      if (attempt >= retries) {
        break;
      }
      // This attempt already failed (network error or internal timeout) —
      // its own timeout must not keep running through the backoff delay.
      if (timeoutHandle !== null) {
        clearTimeout(timeoutHandle);
      }
      attempt += 1;
      // Rejects promptly if the caller aborts mid-backoff — propagates
      // straight out of this catch block, past `finally`'s cleanup, with no
      // further attempt (never re-enters the loop).
      await sleepWithSignal(retryDelayMs * attempt, callerSignal);
    } finally {
      composed?.dispose();
      if (timeoutHandle !== null) {
        clearTimeout(timeoutHandle);
      }
    }
  }

  if (
    firstRetryErrorType !== undefined &&
    !hasUsedRetry(lastError) &&
    !hasUsedRetry(lastResponse)
  ) {
    logPageReadRetry(routeLabelFromUrl(url), firstRetryErrorType, false);
  }

  throw looksLikeError(lastError) ? lastError : new Error(`Failed to fetch ${url}`);
}
