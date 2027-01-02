import { browseCardGridClass } from "@vergeo/ui/src/browse-grid";
import { VendorCard } from "@vergeo/ui/src/vendor-card";
import { VendorLogo } from "@vergeo/ui/src/vendor-logo";
import Link from "next/link";

import { CardLinkPending } from "../plp/card-link-pending";

import { VendorCoverImage } from "./vendor-media";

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
  /** Already pluralised, e.g. "1 product". Omitted when the count is unknown. */
  productCountLabel?: string;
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

export function ShopDirectoryGrid({ locale, vendors, labels }: ShopDirectoryGridProps) {
  return (
    <div className={`motion-fade ${browseCardGridClass}`}>
      {vendors.map((vendor, index) => {
        const locationLine = vendor.landmark
          ? labels.formatNear(vendor.landmark)
          : labels.defaultLocation;
        const lazyCover = index > 1;
        const cardLabel = `${vendor.displayName}. ${labels.viewShop}`;

        return (
          <Link
            key={vendor.id}
            href={`/${locale}/v/${vendor.slug}`}
            className="group min-w-0 rounded-xl no-underline focus-visible:outline-none focus-visible:shadow-focusRing"
            aria-label={cardLabel}
          >
            <CardLinkPending />
            <VendorCard
              compact
              className="h-full"
              name={vendor.displayName}
              categoryLabel=""
              locationLabel={locationLine}
              productCountLabel={vendor.productCountLabel}
              cover={
                vendor.coverUrl ? (
                  <VendorCoverImage
                    coverUrl={vendor.coverUrl}
                    alt=""
                    priority={!lazyCover}
                    sizes="(max-width: 360px) 100vw, (max-width: 720px) 50vw, 320px"
                  />
                ) : undefined
              }
              avatar={
                <VendorLogo
                  src={vendor.logoUrl}
                  name={vendor.displayName}
                  size={56}
                  priority={!lazyCover}
                />
              }
              avatarBare
              trust={
                vendor.preferredBadge
                  ? "preferred"
                  : vendor.verified
                    ? "id_verified"
                    : "self_listed"
              }
              trustLabel={
                vendor.preferredBadge
                  ? labels.preferred
                  : vendor.verified
                    ? labels.verified
                    : undefined
              }
              extraBadge={vendor.foundingShop ? labels.foundingShop : undefined}
              stats={[]}
              ctaLabel={labels.viewShop}
            />
          </Link>
        );
      })}
    </div>
  );
}
