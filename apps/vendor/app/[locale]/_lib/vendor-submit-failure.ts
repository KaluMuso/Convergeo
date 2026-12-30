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

export type VendorNamespaceTranslator = {
  has: (key: string) => boolean;
  (key: string): string;
};

/** Resolve API `vendor.*` keys only when the active route shipped that message. */
export function vendorTranslateMessageKey(
  t: VendorNamespaceTranslator,
): (keyWithoutPrefix: string) => string | undefined {
  return (key) => (t.has(key) ? t(key) : undefined);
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
  }

  return labels.serverFallback;
}

export { isFetchNeverCompleted as vendorRequestNeverReachedServer };
