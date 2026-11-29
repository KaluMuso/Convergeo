import { QrCode } from "@vergeo/ui/src/qr";

import type { PickupCredentials } from "./orders-api";

export type PickupCredentialsLabels = {
  title: string;
  qrLabel: string;
  pinLabel: string;
  stubBody: string;
  pinAria: string;
  /** Gift orders: "We sent the pickup PIN to the person you're gifting." */
  sentToRecipient?: string;
};

type PickupCredentialsBlockProps = {
  pickup: PickupCredentials;
  labels: PickupCredentialsLabels;
};

export function PickupCredentialsBlock({ pickup, labels }: PickupCredentialsBlockProps) {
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
          {pickup.qr_token ? (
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
