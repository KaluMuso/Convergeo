import { browseCardGridClass } from "@vergeo/ui/src/browse-grid";
import { VendorCard } from "@vergeo/ui/src/vendor-card";
import { VendorLogo } from "@vergeo/ui/src/vendor-logo";
import Link from "next/link";

import { categoryDisplayName } from "../category-display-name";
import { CardLinkPending } from "../plp/card-link-pending";

import { vendorTrustForCard, type VendorLadderLabels } from "./vendor-ladder-labels";

export type DirectoryVendorCard = {
  id: string;
  slug: string;
  displayName: string;
  description: string | null;
  logoUrl: string | null;
  preferredBadge: boolean;
  kycTier: number | null;
  commercialTier: string | null;
  verified: boolean;
  landmark: string | null;
  categories: string[];
  ratingAvg: number | null;
  ratingCount: number;
  listingCount: number;
  createdAt?: string | null;
};

type VendorCardGridLabels = {
  listings: string;
  reviews: string;
  rating: string;
  noReviews: string;
  verifiedSince: string;
  preferredBadge: string;
  verifiedBadge: string;
  trustLabels: VendorLadderLabels;
  viewProfile: string;
  defaultLocation: string;
  categoryLabels: Record<string, string>;
};

type VendorCardGridProps = {
  locale: string;
  vendors: DirectoryVendorCard[];
  labels: VendorCardGridLabels;
};

function formatVerifiedYear(createdAt: string | null | undefined): string {
  if (!createdAt) {
    return String(new Date().getFullYear());
  }
  const year = new Date(createdAt).getFullYear();
  return Number.isFinite(year) ? String(year) : String(new Date().getFullYear());
}

export function VendorCardGrid({ locale, vendors, labels }: VendorCardGridProps) {
  return (
    <div className={`motion-fade ${browseCardGridClass}`}>
      {vendors.map((vendor) => {
        const categoryText =
          vendor.categories.length > 0
            ? vendor.categories
                .map((value) => categoryDisplayName(value, labels.categoryLabels))
                .join(", ")
            : labels.listings;
        const ratingValue =
          vendor.ratingAvg !== null && vendor.ratingCount > 0
            ? labels.rating
                // The message declares `{rating, number, ::.1}`; match the whole
                // argument, not just the bare name.
                .replace(/\{rating[^}]*\}/, vendor.ratingAvg.toFixed(1))
                .replace("{count}", String(vendor.ratingCount))
            : labels.noReviews;
        const verifiedLabel = labels.verifiedSince.replace(
          "{year}",
          formatVerifiedYear(vendor.createdAt),
        );
        const trust = vendorTrustForCard(
          { preferredBadge: vendor.preferredBadge, kycTier: vendor.kycTier },
          labels.trustLabels,
        );
        // Plan tier (Bronze…Platinum) is never shown to buyers.
        const trustLabel =
          trust.trust === "id_verified"
            ? verifiedLabel
            : trust.trust === "preferred"
              ? labels.preferredBadge
              : trust.trustLabel;

        return (
          <Link
            key={vendor.id}
            href={`/${locale}/v/${vendor.slug}`}
            className="min-w-0 no-underline"
          >
            <CardLinkPending />
            <VendorCard
              className="card-lift h-full"
              name={vendor.displayName}
              categoryLabel={categoryText}
              locationLabel={vendor.landmark ?? labels.defaultLocation}
              avatar={<VendorLogo src={vendor.logoUrl} name={vendor.displayName} />}
              avatarBare
              trust={trust.trust}
              trustLabel={trustLabel}
              stats={[
                { label: labels.listings, value: String(vendor.listingCount) },
                { label: labels.reviews, value: ratingValue },
              ]}
              ctaLabel={labels.viewProfile}
            />
          </Link>
        );
      })}
    </div>
  );
}
