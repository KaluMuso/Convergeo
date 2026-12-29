import { ApiError, apiErrorSentence, type ApiErrorMessages } from "@vergeo/config";

export type VendorSubmitFailureLabels = {
  /** Shown only when the request never reached the server. */
  network: string;
  /** When the server replied but gave no usable reason. */
  serverFallback: string;
  /** Optional map from `common.apiErrors.*` (via `apiErrorMessages`). */
  apiErrors?: ApiErrorMessages;
  /**
   * Resolve `vendor.*` message keys from API `details.message_key`.
   * Receives the key without the `vendor.` prefix (e.g. `orders.errors.invalidTransition`).
   */
  translateVendorKey?: (keyWithoutPrefix: string) => string | undefined;
};

function isFetchNeverCompleted(error: unknown): boolean {
  if (error instanceof ApiError) {
    return error.status === 0 || error.code === "network_error";
  }
  if (error instanceof TypeError) {
    const message = error.message.toLowerCase();
    return /failed to fetch|fetch failed|networkerror|load failed/.test(message);
  }
  if (error instanceof Error && error.name === "AuthRetryableFetchError") {
    const status = (error as { status?: number }).status;
    return status === undefined || status === 0;
  }
  return false;
}

function readServerReason(error: ApiError): string | null {
  const message = error.message.trim();
  if (message && message !== "Request failed" && message !== "Network request failed") {
    return message;
  }
  const key = error.details?.message_key;
  if (typeof key === "string" && key.length > 0) {
    return null;
  }
  return null;
}

/**
 * Plain sentence for a failed sign-up step, listing save, onboarding submit, or order
 * action. Blames the network only when the request never reached the server.
 */
export function vendorSubmitFailureMessage(
  error: unknown,
  labels: VendorSubmitFailureLabels,
): string {
  if (isFetchNeverCompleted(error)) {
    return labels.network;
  }

  const fromCommon = labels.apiErrors ? apiErrorSentence(error, labels.apiErrors) : null;
  if (fromCommon) {
    return fromCommon;
  }

  if (error instanceof ApiError) {
    const rawKey = error.details?.message_key;
    if (typeof rawKey === "string" && rawKey.startsWith("vendor.") && labels.translateVendorKey) {
      const translated = labels.translateVendorKey(rawKey.slice("vendor.".length));
      if (translated) {
        return translated;
      }
    }
    const serverReason = readServerReason(error);
    if (serverReason) {
      return serverReason;
    }
  }

  return labels.serverFallback;
}

export { isFetchNeverCompleted as vendorRequestNeverReachedServer };
