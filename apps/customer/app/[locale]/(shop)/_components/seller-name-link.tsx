import Link from "next/link";

import { vendorShopHref } from "./search/search-result-href";

const SELLER_LINK_CLASS =
  "relative z-[2] inline-flex min-h-6 max-w-full items-center truncate underline-offset-2 hover:underline focus-visible:outline-none focus-visible:shadow-focusRing";

type SellerNameLinkProps = {
  locale: string;
  vendorSlug: string;
  vendorName: string;
  vendorId?: string;
  className?: string;
  /** When nested under a card overlay link, avoid activating the overlay. */
  stopPropagation?: boolean;
  "data-testid"?: string;
};

export function SellerNameLink({
  locale,
  vendorSlug,
  vendorName,
  vendorId,
  className,
  stopPropagation = false,
  "data-testid": testId = "seller-name-link",
}: SellerNameLinkProps) {
  const slug = vendorSlug.trim();
  if (!slug) {
    return <span className={className}>{vendorName}</span>;
  }

  return (
    <Link
      href={vendorShopHref(locale, slug, vendorName, vendorId)}
      data-testid={testId}
      className={className ? `${SELLER_LINK_CLASS} ${className}` : SELLER_LINK_CLASS}
      onClick={stopPropagation ? (event) => event.stopPropagation() : undefined}
    >
      {vendorName}
    </Link>
  );
}
