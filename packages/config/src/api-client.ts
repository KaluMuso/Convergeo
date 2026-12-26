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

/**
 * How long a read may take before it counts as a network error. Writes have no
 * limit on purpose: giving up on a POST the server may still finish would invite
 * the user to send it twice.
 */
export const API_READ_TIMEOUT_MS = 30_000;

export type ApiClientOptions = {
  baseUrl: string;
  getToken?: () => string | null | Promise<string | null>;
};

export type ApiRequestInit = RequestInit & {
  /** For a read that is a large download and may rightly run longer than the limit. */
  noTimeout?: boolean;
};

function isRead(method: string | undefined): boolean {
  const verb = (method ?? "GET").toUpperCase();
  return verb === "GET" || verb === "HEAD";
}

/** Aborts on the deadline or when the caller's own signal aborts. */
function readDeadline(caller: AbortSignal | null | undefined) {
  const controller = new AbortController();
  const abort = () => controller.abort();
  const timer = setTimeout(abort, API_READ_TIMEOUT_MS);
  if (caller?.aborted) {
    abort();
  }
  caller?.addEventListener("abort", abort, { once: true });

  return {
    signal: controller.signal,
    clear() {
      clearTimeout(timer);
      caller?.removeEventListener("abort", abort);
    },
  };
}

function networkError(): ApiError {
  return new ApiError("network_error", "Network request failed", { status: 0 });
}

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

export function createApiClient(options: ApiClientOptions) {
  const { baseUrl, getToken } = options;
  const normalizedBaseUrl = baseUrl.replace(/\/$/, "");

  async function request<T>(path: string, options: ApiRequestInit = {}): Promise<T> {
    const { noTimeout = false, ...init } = options;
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

    const deadline = !noTimeout && isRead(init.method) ? readDeadline(init.signal) : null;
    const signal = deadline?.signal ?? init.signal;

    let response: Response;
    let payload: unknown = null;
    try {
      try {
        response = await fetch(`${normalizedBaseUrl}${path}`, {
          ...init,
          headers,
          signal,
        });
      } catch {
        throw networkError();
      }

      const contentType = response.headers.get("content-type") ?? "";
      const isJson = contentType.includes("application/json");
      // 204/205 (e.g. DELETE) have no body: calling .json() throws "Unexpected end of JSON input".
      const hasBody = response.status !== 204 && response.status !== 205;
      if (isJson && hasBody) {
        try {
          payload = await response.json();
        } catch {
          // A body cut off by the deadline is a failed read, not an empty one.
          if (deadline?.signal.aborted) {
            throw networkError();
          }
          payload = null; // empty or malformed body
        }
      }
    } finally {
      deadline?.clear();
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

  return { request };
}
