"use client";

import Link from "next/link";

type VendorHomeModuleCardProps = {
  title: string;
  body: string;
  ctaLabel: string;
  ctaHref: string;
  countLabel?: string | null;
  "data-testid"?: string;
};

export function VendorHomeModuleCard({
  title,
  body,
  ctaLabel,
  ctaHref,
  countLabel,
  "data-testid": dataTestId,
}: VendorHomeModuleCardProps) {
  return (
    <section className="rounded-2xl border border-border bg-surface p-4" data-testid={dataTestId}>
      <div className="flex items-start justify-between gap-3">
        <h2 className="text-base font-semibold text-text">{title}</h2>
        {countLabel ? (
          <span className="shrink-0 rounded-full bg-muted px-2 py-0.5 text-xs font-medium text-text-2">
            {countLabel}
          </span>
        ) : null}
      </div>
      <p className="mt-2 text-sm text-text-2">{body}</p>
      <Link
        className="mt-4 inline-flex min-h-11 w-full items-center justify-center rounded-xl bg-primary px-4 text-sm font-semibold text-[var(--primary-btn-fg)] sm:w-auto"
        href={ctaHref}
      >
        {ctaLabel}
      </Link>
    </section>
  );
}
