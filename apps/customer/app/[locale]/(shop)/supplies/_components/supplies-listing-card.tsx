"use client";

import { CloudinaryImageStatic } from "@vergeo/ui/src/media/cloudinary-image-static";
import { ProductCard } from "@vergeo/ui/src/product-card";
import Link from "next/link";

import { WholesaleTierLadder } from "../../_components/pdp/wholesale-tier-ladder";

import type { SuppliesCatalogItem } from "./supplies-api";

export type SuppliesListingCardLabels = {
  moq: string;
  vendor: string;
  noReviews: string;
  reviewCount: string;
  mediaEmpty: string;
};

type SuppliesListingCardProps = {
  locale: string;
  item: SuppliesCatalogItem;
  labels: SuppliesListingCardLabels;
};

function listingHref(
  locale: string,
  item: Pick<SuppliesCatalogItem, "id" | "product_slug">,
): string {
  return item.product_slug
    ? `/${locale}/p/${encodeURIComponent(item.product_slug)}`
    : `/${locale}/l/${encodeURIComponent(item.id)}`;
}

const MEDIA_SIZES = "(max-width: 360px) 50vw, (max-width: 720px) 33vw, 25vw";

export function SuppliesListingCard({ locale, item, labels }: SuppliesListingCardProps) {
  const href = listingHref(locale, item);
  const moq = Math.max(1, item.moq ?? 1);
  const vendorLabel = labels.vendor.replace("{vendor}", item.vendor_name);

  return (
    <li className="flex flex-col gap-2" data-testid="supplies-listing-card">
      <Link
        href={href}
        className="block rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
      >
        <ProductCard
          title={item.title}
          vendorLabel={vendorLabel}
          ngwee={item.price_ngwee}
          rating={item.rating}
          reviewCount={item.review_count}
          noReviewsLabel={labels.noReviews}
          reviewCountLabel={labels.reviewCount.replace("{count}", String(item.review_count))}
          quickAddLabel=""
          wishlistLabel=""
          unavailable={!item.in_stock}
          mediaEmptyLabel={labels.mediaEmpty}
          media={
            item.image_public_id ? (
              <CloudinaryImageStatic
                publicId={item.image_public_id}
                alt={item.title}
                width={360}
                ratio="4/3"
                sizes={MEDIA_SIZES}
                className="aspect-[4/3] w-full object-cover"
              />
            ) : undefined
          }
          meta={
            <span className="text-xs font-medium text-text-2">
              {labels.moq.replace("{count}", String(moq))}
            </span>
          }
        />
      </Link>
      <WholesaleTierLadder
        basePriceNgwee={item.price_ngwee}
        tiers={item.price_tiers ?? []}
        wholesaleEligible
        className="text-xs"
      />
    </li>
  );
}
