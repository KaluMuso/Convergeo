"use client";

import { createApiClient } from "@vergeo/config";
import { useCallback, useState } from "react";

import { getApiBaseUrl } from "../../../../../lib/api-base-url";

type InvoiceDownloadButtonProps = {
  orderId: string;
  accessToken: string | null;
  label: string;
  errorLabel: string;
};

/**
 * A plain `<a href>` cannot send the bearer header, so the owner-scoped PDF
 * stream 401s. Mint a short-lived signed link with the token, then open it.
 */
export function InvoiceDownloadButton({
  orderId,
  accessToken,
  label,
  errorLabel,
}: InvoiceDownloadButtonProps) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  const handleClick = useCallback(async () => {
    if (busy) {
      return;
    }
    setBusy(true);
    setFailed(false);
    try {
      const client = createApiClient({
        baseUrl: getApiBaseUrl(),
        getToken: () => accessToken,
      });
      const signed = await client.request<{ download_url: string }>(
        `/invoices/${orderId}/signed-url`,
      );
      window.location.assign(`${getApiBaseUrl()}${signed.download_url}`);
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }, [accessToken, busy, orderId]);

  return (
    <div className="space-y-2">
      <button
        type="button"
        onClick={handleClick}
        disabled={busy}
        className="inline-flex min-h-11 items-center rounded bg-primary px-4 text-sm font-medium text-surface hover:opacity-90 disabled:opacity-60"
      >
        {label}
      </button>
      {failed ? (
        <p role="alert" className="text-sm text-text-2">
          {errorLabel}
        </p>
      ) : null}
    </div>
  );
}
