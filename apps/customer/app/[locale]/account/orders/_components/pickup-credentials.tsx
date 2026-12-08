"use client";

import { createApiClient } from "@vergeo/config";
import { QrCode } from "@vergeo/ui/src/qr";
import { useVisiblePolling } from "@vergeo/ui/src/use-visible-polling";
import { useCallback, useEffect, useState } from "react";

import { resolveApiBaseUrl } from "../../../../../lib/api-base-url";
import { useSession } from "../../../../../lib/customer-session";

import type { PickupCredentials } from "./orders-api";

export const QR_STALE_AFTER_MS = 85_000;

export type PickupCredentialsLabels = {
  title: string;
  qrLabel: string;
  pinLabel: string;
  stubBody: string;
  pinAria: string;
  /** Gift orders: "We sent the pickup PIN to the person you're gifting." */
  sentToRecipient?: string;
  /** Shown instead of the QR when it could not be refreshed in time. */
  qrRefreshing?: string;
};

type PickupCredentialsBlockProps = {
  pickup: PickupCredentials;
  labels: PickupCredentialsLabels;
  /** When set, the QR is re-fetched while the page is open (each code lives ~90s). */
  orderId?: string;
};

export function PickupCredentialsBlock({
  pickup: initial,
  labels,
  orderId,
}: PickupCredentialsBlockProps) {
  const { session } = useSession();
  const [pickup, setPickup] = useState<PickupCredentials>(initial);
  const token = session?.access_token ?? null;
  const rotating = Boolean(orderId && token && initial.qr_token && !initial.sent_to_recipient);
  const [lastOkAt, setLastOkAt] = useState(() => Date.now());
  const [now, setNow] = useState(() => Date.now());
  const rotateMs = Math.max(10, initial.qr_rotate_seconds ?? 60) * 1000;

  const refresh = useCallback(async () => {
    const baseUrl = resolveApiBaseUrl();
    if (!orderId || !token || !baseUrl) return;
    const client = createApiClient({ baseUrl, getToken: () => token });
    const next = await client.request<PickupCredentials>(
      `/account/orders/${encodeURIComponent(orderId)}/pickup-qr`,
    );
    setPickup(next);
    setLastOkAt(Date.now());
  }, [orderId, token]);

  // Fetch a fresh code straight away (the server-rendered one may be old), then every minute.
  useVisiblePolling(refresh, rotateMs, rotating);
  useEffect(() => {
    if (rotating) void refresh().catch(() => undefined);
  }, [rotating, refresh]);
  // Codes die ~90s after minting: if a refresh failed (dropped data, expired
  // session), hide the QR rather than show one the vendor's scanner will reject.
  useEffect(() => {
    if (!rotating) return undefined;
    const id = setInterval(() => setNow(Date.now()), 5000);
    return () => clearInterval(id);
  }, [rotating]);
  const qrStale = rotating && now - lastOkAt > QR_STALE_AFTER_MS;

  return (
    <section
      aria-labelledby="pickup-credentials-heading"
      className="space-y-3 rounded border border-border bg-surface p-4"
    >
      <h3 id="pickup-credentials-heading" className="font-display text-h3 text-display-ink">
        {labels.title}
      </h3>

      {pickup.sent_to_recipient ? (
        <p className="text-sm text-text-2">{labels.sentToRecipient}</p>
      ) : pickup.stub ? (
        <p className="text-sm text-text-2">{labels.stubBody}</p>
      ) : (
        <div className="space-y-4">
          {pickup.qr_token && qrStale ? (
            <p role="status" className="text-sm text-text-2">
              {labels.qrRefreshing}
            </p>
          ) : pickup.qr_token ? (
            <div className="space-y-1">
              <p className="text-sm font-medium text-display-ink">{labels.qrLabel}</p>
              {/* Real scannable QR (inline SVG, rendered on the server). The vendor scanner
                  posts the decoded string as-is, so the QR value is the raw token. */}
              <div data-pickup-qr={pickup.qr_token}>
                <QrCode
                  value={pickup.qr_token}
                  title={labels.qrLabel}
                  size={200}
                  className="mx-auto rounded border border-border bg-white"
                />
              </div>
            </div>
          ) : null}
          {pickup.pin ? (
            <div className="space-y-1">
              <p className="text-sm font-medium text-display-ink">{labels.pinLabel}</p>
              <p
                aria-label={labels.pinAria.replace("{pin}", pickup.pin)}
                className="rounded bg-bg-2 p-3 font-mono text-lg tracking-widest text-display-ink"
              >
                {pickup.pin}
              </p>
            </div>
          ) : null}
        </div>
      )}
    </section>
  );
}
