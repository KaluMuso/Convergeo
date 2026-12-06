import Link from "next/link";

import { vendorShopHref } from "./search/search-result-href";

const SELLER_LINK_CLASS =
  "relative z-[2] inline-flex min-h-6 max-w-full items-center truncate underline-offset-2 hover:underline focus-visible:outline-none focus-visible:shadow-focusRing";

const VENDOR_PLACEHOLDERS = ["{vendor}", "{name}"] as const;

function resolveVendorPlaceholder(template: string): (typeof VENDOR_PLACEHOLDERS)[number] | null {
  for (const token of VENDOR_PLACEHOLDERS) {
    if (template.includes(token)) {
      return token;
    }
  }
  return null;
}

type SoldByVendorLabelProps = {
  /** Localised template, e.g. `Sold by {vendor}` — only the name token becomes a link. */
  template: string;
  locale: string;
  vendorName: string;
  vendorSlug?: string | null;
  vendorId?: string;
  className?: string;
  stopPropagation?: boolean;
  "data-testid"?: string;
};

/** Renders a seller line with the name linked when a shop slug exists; keeps any prefix/suffix copy. */
export function SoldByVendorLabel({
  template,
  locale,
  vendorName,
  vendorSlug,
  vendorId,
  className,
  stopPropagation = false,
  "data-testid": testId,
}: SoldByVendorLabelProps) {
  const slug = vendorSlug?.trim() ?? "";
  const placeholder = resolveVendorPlaceholder(template);

  if (!placeholder || !slug) {
    return (
      <span className={className}>{template.replace(placeholder ?? "{vendor}", vendorName)}</span>
    );
  }

  const [before, after] = template.split(placeholder);
  return (
    <span className={className}>
      {before}
      <SellerNameLink
        locale={locale}
        vendorSlug={slug}
        vendorName={vendorName}
        vendorId={vendorId}
        stopPropagation={stopPropagation}
        data-testid={testId}
      />
      {after}
    </span>
  );
}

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
