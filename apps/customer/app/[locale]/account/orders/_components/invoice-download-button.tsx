"use client";

import { useCallback, useState } from "react";

import { getApiBaseUrl } from "../../../../../lib/api-base-url";

type InvoiceDownloadButtonProps = {
  orderId: string;
  accessToken: string | null;
  label: string;
  errorLabel: string;
};

/** Safari reads the file after the click, so the address must outlive it. */
const REVOKE_AFTER_MS = 60_000;

/**
 * Fetches the PDF with the buyer's own sign-in and saves it. No link to the
 * invoice is made, so none ends up in the browser history or gets passed on.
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
      const response = await fetch(`${getApiBaseUrl()}/invoices/${encodeURIComponent(orderId)}`, {
        headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
        cache: "no-store",
      });
      if (!response.ok) {
        throw new Error(`invoice download failed: ${response.status}`);
      }
      const url = URL.createObjectURL(await response.blob());
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `convergeo-invoice-${orderId.slice(0, 8)}.pdf`;
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(() => URL.revokeObjectURL(url), REVOKE_AFTER_MS);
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
