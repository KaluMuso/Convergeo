import Link from "next/link";

type HomeMobileFooterProps = {
  locale: string;
  labels: {
    navLabel: string;
    terms: string;
    returns: string;
    help: string;
    contact: string;
  };
};

/**
 * Phone-only legal/help links at the end of the home feed. The full marketing
 * footer stays in the desktop FAB sheet; this strip keeps Terms and support
 * one tap away without scrolling past infinite content.
 */
export function HomeMobileFooter({ locale, labels }: HomeMobileFooterProps) {
  return (
    <footer
      className="border-t border-border bg-bg px-4 py-4 md:hidden"
      data-testid="home-mobile-footer"
    >
      <nav aria-label={labels.navLabel}>
        <ul className="m-0 flex list-none flex-wrap items-center justify-center gap-x-4 gap-y-2 p-0 text-sm text-text-2">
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
        </ul>
      </nav>
    </footer>
  );
}
