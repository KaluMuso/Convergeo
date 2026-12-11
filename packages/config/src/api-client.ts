export type ApiErrorEnvelope = {
  error: {
    code: string;
    message: string;
    details?: Record<string, unknown>;
    request_id: string;
  };
};

export class ApiError extends Error {
  readonly code: string;
  readonly requestId: string;
  readonly status: number;
  readonly details: Record<string, unknown>;

  constructor(
    code: string,
    message: string,
    options: {
      requestId?: string;
      status?: number;
      details?: Record<string, unknown>;
    } = {},
  ) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.requestId = options.requestId ?? "unknown";
    this.status = options.status ?? 500;
    this.details = options.details ?? {};
  }
}

/**
 * App-wide default request headers (e.g. the vendor app's acting-branch header
 * `X-Vendor-Branch`). Registered once by an app; a header set explicitly on a
 * request always wins. Returns nothing when there is nothing to add.
 */
export type ApiDefaultHeadersProvider = () => Record<string, string> | null | undefined;

let defaultHeadersProvider: ApiDefaultHeadersProvider | null = null;

export function setApiDefaultHeaders(provider: ApiDefaultHeadersProvider | null): void {
  defaultHeadersProvider = provider;
}

/** Per-attempt timeout for browser/API client calls (mobile-first; fail before hung UI). */
export const DEFAULT_API_CLIENT_TIMEOUT_MS = 15_000;

/** Automatic retries for idempotent GETs only (one retry = two attempts). */
export const DEFAULT_API_CLIENT_GET_RETRIES = 1;

const DEFAULT_RETRY_DELAY_MS = 250;

export type ApiClientOptions = {
  baseUrl: string;
  getToken?: () => string | null | Promise<string | null>;
  timeoutMs?: number;
  /** Retries after the first attempt for GET/HEAD only. 0 disables retry. */
  getRetries?: number;
  retryDelayMs?: number;
};

function isApiErrorEnvelope(value: unknown): value is ApiErrorEnvelope {
  if (!value || typeof value !== "object") {
    return false;
  }

  const error = (value as ApiErrorEnvelope).error;
  return (
    typeof error === "object" &&
    error !== null &&
    typeof error.code === "string" &&
    typeof error.message === "string" &&
    typeof error.request_id === "string"
  );
}

function requestMethod(init: RequestInit): string {
  return (init.method ?? "GET").toUpperCase();
}

function isIdempotentMethod(method: string): boolean {
  return method === "GET" || method === "HEAD";
}

function composeSignals(signals: AbortSignal[]): { signal: AbortSignal; dispose: () => void } {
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

function isTimeoutAbort(reason: unknown): boolean {
  return (
    (typeof DOMException !== "undefined" &&
      reason instanceof DOMException &&
      reason.name === "TimeoutError") ||
    (typeof reason === "object" && reason !== null && (reason as Error).name === "TimeoutError")
  );
}

async function parseApiResponse<T>(response: Response): Promise<T> {
  const contentType = response.headers.get("content-type") ?? "";
  const isJson = contentType.includes("application/json");
  const hasBody = response.status !== 204 && response.status !== 205;
  let payload: unknown = null;
  if (isJson && hasBody) {
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
  }

  if (!response.ok) {
    if (isApiErrorEnvelope(payload)) {
      throw new ApiError(payload.error.code, payload.error.message, {
        requestId: payload.error.request_id,
        status: response.status,
        details: payload.error.details ?? {},
      });
    }

    throw new ApiError("unknown_error", "Request failed", { status: response.status });
  }

  return payload as T;
}

export function createApiClient(options: ApiClientOptions) {
  const {
    baseUrl,
    getToken,
    timeoutMs = DEFAULT_API_CLIENT_TIMEOUT_MS,
    getRetries = DEFAULT_API_CLIENT_GET_RETRIES,
    retryDelayMs = DEFAULT_RETRY_DELAY_MS,
  } = options;
  const normalizedBaseUrl = baseUrl.replace(/\/$/, "");

  async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const method = requestMethod(init);
    const retries = isIdempotentMethod(method) ? getRetries : 0;

    const headers = new Headers(init.headers);

    const defaults = defaultHeadersProvider?.();
    if (defaults) {
      for (const [name, value] of Object.entries(defaults)) {
        if (!headers.has(name)) {
          headers.set(name, value);
        }
      }
    }

    if (init.body && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }

    if (getToken) {
      const token = await getToken();
      if (token) {
        headers.set("Authorization", `Bearer ${token}`);
      }
    }

    const callerSignal = init.signal ?? undefined;
    let attempt = 0;
    let lastError: unknown;

    while (attempt <= retries) {
      const timeoutController = timeoutMs > 0 ? new AbortController() : null;
      const timeoutHandle =
        timeoutController === null
          ? null
          : setTimeout(
              () => timeoutController.abort(new DOMException("Attempt timed out", "TimeoutError")),
              timeoutMs,
            );

      const signals = [callerSignal, timeoutController?.signal].filter(
        (signal): signal is AbortSignal => signal != null,
      );
      const composed = signals.length > 0 ? composeSignals(signals) : null;

      try {
        const response = await fetch(`${normalizedBaseUrl}${path}`, {
          ...init,
          headers,
          signal: composed?.signal,
        });

        if (!response.ok && response.status >= 500 && attempt < retries) {
          if (timeoutHandle !== null) {
            clearTimeout(timeoutHandle);
          }
          attempt += 1;
          await sleepWithSignal(retryDelayMs * attempt, callerSignal);
          continue;
        }

        return await parseApiResponse<T>(response);
      } catch (error) {
        if (error instanceof ApiError) {
          throw error;
        }
        if (callerSignal?.aborted) {
          throw error;
        }
        const timedOut =
          timeoutController?.signal.aborted === true &&
          isTimeoutAbort(timeoutController.signal.reason);
        lastError = timedOut
          ? new ApiError("request_timeout", "Request timed out", { status: 0 })
          : new ApiError("network_error", "Network request failed", { status: 0 });
        if (attempt >= retries) {
          throw lastError;
        }
        if (timeoutHandle !== null) {
          clearTimeout(timeoutHandle);
        }
        attempt += 1;
        await sleepWithSignal(retryDelayMs * attempt, callerSignal);
      } finally {
        composed?.dispose();
        if (timeoutHandle !== null) {
          clearTimeout(timeoutHandle);
        }
      }
    }

    if (lastError instanceof ApiError) {
      throw lastError;
    }
    throw new ApiError("network_error", "Network request failed", { status: 0 });
  }

  return { request };
}
