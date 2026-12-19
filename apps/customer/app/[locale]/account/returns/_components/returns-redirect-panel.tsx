"use client";

import { LinkButton } from "@vergeo/ui/src/link-button";
import { Spinner } from "@vergeo/ui/src/spinner";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

export type ReturnsRedirectLabels = {
  title: string;
  body: string;
  cta: string;
  redirecting: string;
};

type Props = {
  locale: string;
  labels: ReturnsRedirectLabels;
};

export function ReturnsRedirectPanel({ locale, labels }: Props) {
  const router = useRouter();
  const ordersHref = `/${locale}/account/orders?from=returns`;

  useEffect(() => {
    const timer = window.setTimeout(() => {
      router.replace(ordersHref);
    }, 1500);
    return () => window.clearTimeout(timer);
  }, [ordersHref, router]);

  return (
    <section
      className="min-w-0 space-y-4 overflow-x-hidden"
      data-testid="returns-redirect-panel"
      aria-live="polite"
    >
      <header className="max-w-2xl space-y-1">
        <h2 className="font-display text-h2 text-display-ink">{labels.title}</h2>
        <p className="text-sm text-text-2">{labels.body}</p>
      </header>
      <div className="flex flex-col items-start gap-4 sm:flex-row sm:items-center">
        <Spinner label={labels.redirecting} />
        <LinkButton
          href={ordersHref}
          variant="primary"
          className="min-h-11 text-sm"
          LinkComponent={Link}
        >
          {labels.cta}
        </LinkButton>
      </div>
    </section>
  );
}
