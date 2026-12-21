import Link from "next/link";

import type { ReactNode } from "react";

type AuthSlimFooterProps = {
  locale: string;
  labels: {
    navLabel: string;
    help: string;
    privacy: string;
    terms: string;
    returns: string;
    contact: string;
    whatsapp: string;
  };
  /** wa.me link; null when NEXT_PUBLIC_SUPPORT_WHATSAPP is unset (link hidden). */
  whatsappHref?: string | null;
  localeSwitcher: ReactNode;
};

export function AuthSlimFooter({
  locale,
  labels,
  whatsappHref,
  localeSwitcher,
}: AuthSlimFooterProps) {
  return (
    <footer className="border-t border-border bg-bg px-4 py-5" data-testid="auth-slim-footer">
      <div className="mx-auto flex w-full max-w-[400px] flex-col items-center gap-3 text-sm text-text-2">
        <nav aria-label={labels.navLabel}>
          <ul className="m-0 flex list-none flex-wrap items-center justify-center gap-x-4 gap-y-1 p-0">
            <li>
              <Link
                href={`/${locale}/legal/terms`}
                className="inline-flex min-h-11 items-center rounded-sm px-1 font-medium text-primary underline-offset-2 hover:underline focus-visible:outline-none focus-visible:shadow-focusRing"
              >
                {labels.terms}
              </Link>
            </li>
            <li>
              <Link
                href={`/${locale}/legal/returns`}
                className="inline-flex min-h-11 items-center rounded-sm px-1 font-medium text-primary underline-offset-2 hover:underline focus-visible:outline-none focus-visible:shadow-focusRing"
              >
                {labels.returns}
              </Link>
            </li>
            <li>
              <Link
                href={`/${locale}/help`}
                className="inline-flex min-h-11 items-center rounded-sm px-1 font-medium text-primary underline-offset-2 hover:underline focus-visible:outline-none focus-visible:shadow-focusRing"
              >
                {labels.help}
              </Link>
            </li>
            <li>
              <Link
                href={`/${locale}/contact`}
                className="inline-flex min-h-11 items-center rounded-sm px-1 font-medium text-primary underline-offset-2 hover:underline focus-visible:outline-none focus-visible:shadow-focusRing"
              >
                {labels.contact}
              </Link>
            </li>
            <li>
              <Link
                href={`/${locale}/legal/privacy`}
                className="inline-flex min-h-11 items-center rounded-sm px-1 font-medium text-primary underline-offset-2 hover:underline focus-visible:outline-none focus-visible:shadow-focusRing"
              >
                {labels.privacy}
              </Link>
            </li>
            {whatsappHref ? (
              <li>
                <Link
                  href={whatsappHref}
                  className="inline-flex min-h-11 items-center rounded-sm px-1 font-medium text-primary underline-offset-2 hover:underline focus-visible:outline-none focus-visible:shadow-focusRing"
                >
                  {labels.whatsapp}
                </Link>
              </li>
            ) : null}
          </ul>
        </nav>
        <div className="flex items-center justify-center">{localeSwitcher}</div>
      </div>
    </footer>
  );
}
