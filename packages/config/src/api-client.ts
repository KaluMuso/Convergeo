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

export type ApiClientOptions = {
  baseUrl: string;
  getToken?: () => string | null | Promise<string | null>;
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

export function createApiClient(options: ApiClientOptions) {
  const { baseUrl, getToken } = options;
  const normalizedBaseUrl = baseUrl.replace(/\/$/, "");

  async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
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

    let response: Response;
    try {
      response = await fetch(`${normalizedBaseUrl}${path}`, {
        ...init,
        headers,
      });
    } catch {
      throw new ApiError("network_error", "Network request failed", { status: 0 });
    }

    const contentType = response.headers.get("content-type") ?? "";
    const isJson = contentType.includes("application/json");
    // 204/205 (e.g. DELETE) have no body: calling .json() throws "Unexpected end of JSON input".
    const hasBody = response.status !== 204 && response.status !== 205;
    let payload: unknown = null;
    if (isJson && hasBody) {
      try {
        payload = await response.json();
      } catch {
        payload = null; // empty or malformed body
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

  return { request };
}
