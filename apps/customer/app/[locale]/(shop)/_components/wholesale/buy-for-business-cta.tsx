"use client";

import { LinkButton } from "@vergeo/ui/src/link-button";
import Link from "next/link";

import { usePilotHideConfig } from "../../../../../lib/pilot-hide-context";

type BuyForBusinessCtaProps = {
  locale: string;
  heading: string;
  body: string;
  applyLabel: string;
  className?: string;
};

export function BuyForBusinessCta({
  locale,
  heading,
  body,
  applyLabel,
  className,
}: BuyForBusinessCtaProps) {
  const { businessBuyers } = usePilotHideConfig();
  if (!businessBuyers) {
    return null;
  }

  return (
    <aside
      className={className}
      data-testid="buy-for-business-cta"
      aria-labelledby="buy-for-business-heading"
    >
      <h2 id="buy-for-business-heading" className="m-0 text-base font-semibold text-text">
        {heading}
      </h2>
      <p className="mt-1 mb-3 text-sm text-text-2">{body}</p>
      <LinkButton asChild variant="secondary" className="w-full sm:w-auto">
        <Link href={`/${locale}/account/business`}>{applyLabel}</Link>
      </LinkButton>
    </aside>
  );
}