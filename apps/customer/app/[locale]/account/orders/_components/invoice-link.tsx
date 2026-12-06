import { InvoiceDownloadButton } from "./invoice-download-button";

import type { InvoiceLink } from "./orders-api";

export type InvoiceLinkLabels = {
  title: string;
  download: string;
  stubHelp: string;
  unavailable: string;
  error: string;
};

type InvoiceLinkBlockProps = {
  invoice: InvoiceLink | null;
  orderId: string;
  accessToken: string | null;
  labels: InvoiceLinkLabels;
};

export function InvoiceLinkBlock({ invoice, orderId, accessToken, labels }: InvoiceLinkBlockProps) {
  if (!invoice) {
    return (
      <section className="rounded border border-border bg-surface p-4">
        <h3 className="font-display text-h3 text-display-ink">{labels.title}</h3>
        <p className="mt-2 text-sm text-text-2">{labels.unavailable}</p>
      </section>
    );
  }

  return (
    <section
      aria-labelledby="invoice-link-heading"
      className="space-y-2 rounded border border-border bg-surface p-4"
    >
      <h3 id="invoice-link-heading" className="font-display text-h3 text-display-ink">
        {labels.title}
      </h3>
      <InvoiceDownloadButton
        orderId={orderId}
        accessToken={accessToken}
        label={labels.download}
        errorLabel={labels.error}
      />
    </section>
  );
}
