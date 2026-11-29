import { browseCardGridClass } from "@vergeo/ui/src/browse-grid";
import { CloudinaryImageStatic } from "@vergeo/ui/src/media/cloudinary-image-static";
import { VendorCard } from "@vergeo/ui/src/vendor-card";
import Link from "next/link";

import { absoluteApiUrl } from "../../../../lib/api-base-url";
import { fetchJson } from "../../../../lib/fetch-json";
import { ExternalUrlImage } from "../../../../lib/media/external-url-image";

import { categoryDisplayName } from "./category-display-name";
import {
  vendorCommercialTier,
  vendorTrustForCard,
  type VendorLadderLabels,
} from "./directory/vendor-ladder-labels";

import type { VendorRailItem } from "./home-default";

const NEW_SHOPS_LIMIT = 6;
const DIRECTORY_SCAN_SIZE = 48;
const WEEK_MS = 7 * 24 * 60 * 60 * 1000;

type DirectoryListItem = {
  id: string;
  slug: string;
  display_name: string;
  logo_url: string | null;
  preferred_badge: boolean;
  kyc_tier: number | null;
  commercial_tier: string | null;
  verified: boolean;
  landmark: string | null;
  categories: string[];
  rating_avg: number | null;
  rating_count: number;
  listing_count: number;
  created_at?: string | null;
};

function mapToVendorRail(item: DirectoryListItem): VendorRailItem {
  return {
    id: item.id,
    slug: item.slug,
    displayName: item.display_name,
    logoUrl: item.logo_url,
    preferredBadge: item.preferred_badge,
    kycTier: item.kyc_tier,
    commercialTier: item.commercial_tier,
    verified: item.verified,
    landmark: item.landmark,
    categories: item.categories,
    ratingAvg: item.rating_avg,
    ratingCount: item.rating_count,
    listingCount: item.listing_count,
  };
}

function isActiveThisWeek(row: DirectoryListItem, nowMs: number): boolean {
  if (row.listing_count < 1) {
    return false;
  }
  const created = row.created_at;
  if (!created) {
    return false;
  }
  const createdMs = Date.parse(created);
  if (!Number.isFinite(createdMs)) {
    return false;
  }
  return nowMs - createdMs <= WEEK_MS;
}

/** Recent active vendors (joined in the last 7 days with live listings). Empty when unknown. */
export async function fetchNewShopsThisWeek(
  limit: number = NEW_SHOPS_LIMIT,
): Promise<VendorRailItem[]> {
  try {
    const url = absoluteApiUrl(`/directory?page=1&page_size=${DIRECTORY_SCAN_SIZE}`);
    if (!url) {
      return [];
    }
    const data = await fetchJson<{ items?: DirectoryListItem[] }>(url, {
      next: { revalidate: 60 },
    });
    const now = Date.now();
    const recent = (data.items ?? [])
      .filter((row) => isActiveThisWeek(row, now))
      .sort((left, right) => Date.parse(right.created_at ?? "") - Date.parse(left.created_at ?? ""))
      .slice(0, limit)
      .map(mapToVendorRail);
    return recent;
  } catch {
    return [];
  }
}

type VendorsRailLabels = {
  listings: string;
  reviews: string;
  rating: string;
  noReviews: string;
  preferred: string;
  verified: string;
  location: string;
  view: string;
  trustLabels: VendorLadderLabels;
};

function vendorRailLogo(logoUrl: string) {
  if (!logoUrl.startsWith("http://") && !logoUrl.startsWith("https://")) {
    return (
      <CloudinaryImageStatic
        publicId={logoUrl}
        alt=""
        width={112}
        ratio="1/1"
        className="h-full w-full object-cover"
      />
    );
  }
  return <ExternalUrlImage src={logoUrl} alt="" className="h-full w-full object-cover" />;
}

export function HomeNewShopsRail({
  id,
  title,
  viewAllHref,
  viewAllLabel,
  vendors,
  locale,
  labels,
}: {
  id: string;
  title: string;
  viewAllHref: string;
  viewAllLabel: string;
  vendors: VendorRailItem[];
  locale: string;
  labels: VendorsRailLabels;
}) {
  if (vendors.length === 0) {
    return null;
  }

  return (
    <section aria-labelledby={id} className="home-rail flex flex-col gap-2 motion-fade">
      <div className="v-fab-clear flex items-baseline justify-between gap-3">
        <h2 id={id} className="font-display text-h3 font-bold text-display-ink">
          {title}
        </h2>
        <Link href={viewAllHref} className="-my-3 shrink-0 py-3 text-sm font-medium text-primary">
          {viewAllLabel}
        </Link>
      </div>
      <div className={browseCardGridClass}>
        {vendors.map((vendor) => {
          const categoryText =
            vendor.categories.length > 0
              ? vendor.categories.map((value) => categoryDisplayName(value)).join(", ")
              : labels.listings;
          const ratingValue =
            vendor.ratingAvg !== null && vendor.ratingCount > 0
              ? labels.rating
                  .replace("{rating}", vendor.ratingAvg.toFixed(1))
                  .replace("{count}", String(vendor.ratingCount))
              : labels.noReviews;
          const trust = vendorTrustForCard(
            { preferredBadge: vendor.preferredBadge, kycTier: vendor.kycTier },
            labels.trustLabels,
          );
          const commercial = vendorCommercialTier(vendor.commercialTier, labels.trustLabels);
          const trustLabel =
            trust.trust === "preferred"
              ? labels.preferred
              : trust.trust === "sector_verified"
                ? labels.trustLabels.trust.sector_verified
                : trust.trust === "id_verified"
                  ? labels.verified
                  : trust.trustLabel;

          return (
            <Link
              key={vendor.id}
              href={`/${locale}/v/${vendor.slug}`}
              className="min-w-0 no-underline"
            >
              <VendorCard
                name={vendor.displayName}
                categoryLabel={categoryText}
                locationLabel={vendor.landmark ?? labels.location}
                avatar={vendor.logoUrl ? vendorRailLogo(vendor.logoUrl) : undefined}
                trust={trust.trust}
                trustLabel={trustLabel}
                tier={commercial.tier}
                tierLabel={commercial.tierLabel}
                stats={[
                  { label: labels.listings, value: String(vendor.listingCount) },
                  { label: labels.reviews, value: ratingValue },
                ]}
                ctaLabel={labels.view}
              />
            </Link>
          );
        })}
      </div>
    </section>
  );
}
