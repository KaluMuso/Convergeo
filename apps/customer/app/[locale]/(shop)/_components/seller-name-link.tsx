import Link from "next/link";

import { vendorShopHref } from "./search/search-result-href";

const SELLER_LINK_CLASS =
  "relative z-[2] inline-flex min-h-11 min-w-11 max-w-full items-center break-words [overflow-wrap:anywhere] underline-offset-2 hover:underline focus-visible:outline-none focus-visible:shadow-focusRing";

/**
 * Inline variant for tight cards: the name flows as plain text, so a long name is cut by the
 * parent's clamp part-way (`Sold by Demo S...`) instead of the whole name being dropped.
 */
const SELLER_LINK_FLOW_CLASS =
  "relative z-[2] pb-2.5 pt-1.5 underline-offset-2 hover:underline focus-visible:outline-none focus-visible:shadow-focusRing before:absolute before:inset-x-0 before:top-1/2 before:h-11 before:-translate-y-1/2 before:content-['']";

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
  /** `flow` lets the name wrap and clip like text; the default keeps a 44px tall link. */
  variant?: "default" | "flow";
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
  variant = "default",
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
        variant={variant}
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
  variant?: "default" | "flow";
  "data-testid"?: string;
};

export function SellerNameLink({
  locale,
  vendorSlug,
  vendorName,
  vendorId,
  className,
  stopPropagation = false,
  variant = "default",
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
      className={
        className
          ? `${variant === "flow" ? SELLER_LINK_FLOW_CLASS : SELLER_LINK_CLASS} ${className}`
          : variant === "flow"
            ? SELLER_LINK_FLOW_CLASS
            : SELLER_LINK_CLASS
      }
      onClick={stopPropagation ? (event) => event.stopPropagation() : undefined}
    >
      {vendorName}
    </Link>
  );
}
