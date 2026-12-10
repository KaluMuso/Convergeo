"use client";

import { Input } from "@vergeo/ui/src/input";

/** Minimal labels for the static checkout LCP skeleton — no imports from the checkout shell. */
export type CheckoutEntrySkeletonLabels = {
  pageTitle: string;
  contact: {
    title: string;
    subtitle: string;
    countryCode: string;
    nationalNumber: string;
    phonePlaceholder: string;
  };
};

/**
 * Static, effect-free placeholder: same heading + contact subtitle (the LCP
 * text of the cart checkout) plus inert skeletons. It must NOT mount
 * CheckoutShell, whose effects create a product checkout session.
 */
export function CheckoutEntrySkeleton({ labels }: { labels: CheckoutEntrySkeletonLabels }) {
  return (
    <div className="space-y-6" aria-busy="true" data-testid="checkout-entry-skeleton">
      <h1 className="font-display text-h1 text-display-ink">{labels.pageTitle}</h1>
      <div className="space-y-4">
        <div className="space-y-1">
          <h2 className="font-display text-h2 text-display-ink">{labels.contact.title}</h2>
          <p className="font-body text-sm text-text-2">{labels.contact.subtitle}</p>
        </div>
        <div className="flex flex-col gap-4">
          <div className="space-y-2">
            <span className="block h-4 w-32 animate-pulse rounded bg-bg-2" aria-hidden />
            <div className="flex min-w-0 gap-2">
              <Input
                size="lg"
                className="w-24 shrink-0 text-center font-mono"
                value={labels.contact.countryCode}
                readOnly
                tabIndex={-1}
                aria-label={labels.contact.countryCode}
              />
              <Input
                size="lg"
                className="min-w-0 flex-1 font-mono"
                type="tel"
                inputMode="numeric"
                autoComplete="tel-national"
                placeholder={labels.contact.phonePlaceholder}
                aria-label={labels.contact.nationalNumber}
                readOnly
                tabIndex={-1}
                value=""
              />
            </div>
            <span className="block h-3 w-[70%] animate-pulse rounded bg-bg-2" aria-hidden />
          </div>
          <span className="block h-12 w-full animate-pulse rounded bg-bg-2" aria-hidden />
        </div>
      </div>
    </div>
  );
}
