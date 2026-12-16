import { browseCardGridClass } from "@vergeo/ui/src/browse-grid";
import Link from "next/link";

import { categoryDisplayName } from "../category-display-name";

import { vendorInitials, VendorCoverImage, VendorLogoImage } from "./vendor-media";

export type ShopDirectoryVendor = {
  id: string;
  slug: string;
  displayName: string;
  logoUrl: string | null;
  coverUrl: string | null;
  preferredBadge: boolean;
  verified: boolean;
  landmark: string | null;
  categories: string[];
  ratingCount: number;
  foundingShop?: boolean;
};

export type ShopDirectoryGridLabels = {
  viewShop: string;
  newShop: string;
  foundingShop: string;
  formatNear: (landmark: string) => string;
  defaultLocation: string;
  verified: string;
  preferred: string;
  categoryLabels: Record<string, string>;
};

type ShopDirectoryGridProps = {
  locale: string;
  vendors: ShopDirectoryVendor[];
  labels: ShopDirectoryGridLabels;
};

const COVER_BAND = "bg-gradient-to-br from-primary via-primary to-accent";

export function ShopDirectoryGrid({ locale, vendors, labels }: ShopDirectoryGridProps) {
  return (
    <div className={`motion-fade ${browseCardGridClass}`}>
      {vendors.map((vendor, index) => {
        const categoryText =
          vendor.categories.length > 0
            ? categoryDisplayName(vendor.categories[0]!, labels.categoryLabels)
            : "";
        const locationLine = vendor.landmark
          ? labels.formatNear(vendor.landmark)
          : labels.defaultLocation;
        const lazyCover = index > 1;
        const cardLabel = `${vendor.displayName}. ${labels.viewShop}`;

        return (
          <Link
            key={vendor.id}
            href={`/${locale}/v/${vendor.slug}`}
            className="group min-w-0 rounded-xl border border-border bg-surface no-underline shadow-sm transition-shadow hover:shadow-md focus-visible:outline-none focus-visible:shadow-focusRing"
            aria-label={cardLabel}
          >
            <article className="flex h-full flex-col overflow-hidden rounded-xl">
              <div className="relative">
                <div className="aspect-[21/9] w-full overflow-hidden">
                  {vendor.coverUrl ? (
                    <VendorCoverImage
                      coverUrl={vendor.coverUrl}
                      alt=""
                      priority={!lazyCover}
                      sizes="(max-width: 360px) 100vw, (max-width: 720px) 50vw, 320px"
                    />
                  ) : (
                    <div aria-hidden className={`h-full w-full ${COVER_BAND}`} />
                  )}
                </div>
                <div
                  className="pointer-events-none absolute bottom-0 left-3 z-10 flex h-[3.5rem] w-[3.5rem] translate-y-1/2 items-center justify-center overflow-hidden rounded-full border-[3px] border-surface bg-surface shadow-sm sm:h-16 sm:w-16"
                  aria-hidden
                >
                  {vendor.logoUrl ? (
                    <VendorLogoImage
                      logoUrl={vendor.logoUrl}
                      alt=""
                      contain
                      priority={!lazyCover}
                      sizes="80px"
                    />
                  ) : (
                    <span className="flex h-full w-full items-center justify-center bg-primary-tint font-display text-lg font-bold text-primary-deep">
                      {vendorInitials(vendor.displayName)}
                    </span>
                  )}
                </div>
              </div>

              <div className="flex min-h-0 flex-1 flex-col gap-1 px-3 pb-3 pt-9">
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="m-0 min-w-0 flex-1 truncate font-display text-base font-semibold text-display-ink">
                    {vendor.displayName}
                  </h3>
                  {vendor.foundingShop ? (
                    <span className="shrink-0 rounded-pill bg-accent-tint px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide text-accent-deep">
                      {labels.foundingShop}
                    </span>
                  ) : null}
                </div>
                {categoryText ? (
                  <p className="m-0 truncate text-sm text-text-2">{categoryText}</p>
                ) : null}
                <p className="m-0 truncate text-sm text-text-3">{locationLine}</p>
                <div className="mt-auto flex flex-wrap items-center gap-2 pt-2">
                  {vendor.ratingCount === 0 ? (
                    <span className="text-xs font-medium text-text-3">{labels.newShop}</span>
                  ) : null}
                  {vendor.verified ? (
                    <span className="text-xs font-medium text-primary">{labels.verified}</span>
                  ) : null}
                  {vendor.preferredBadge ? (
                    <span className="text-xs font-medium text-accent-deep">{labels.preferred}</span>
                  ) : null}
                </div>
                <span
                  aria-hidden
                  className="mt-3 inline-flex min-h-11 w-full items-center justify-center rounded-pill border border-primary bg-primary-tint px-4 text-sm font-semibold text-primary-deep group-hover:bg-primary group-hover:text-[var(--primary-btn-fg)]"
                >
                  {labels.viewShop}
                </span>
              </div>
            </article>
          </Link>
        );
      })}
    </div>
  );
}
