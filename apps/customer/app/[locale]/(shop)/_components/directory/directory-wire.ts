import type { ShopDirectoryVendor } from "./shop-directory-grid";

/** One shop row as the public directory API returns it. */
export type DirectoryVendorWire = {
  id: string;
  slug: string;
  display_name: string;
  logo_url: string | null;
  cover_url?: string | null;
  preferred_badge: boolean;
  verified: boolean;
  founding_shop?: boolean;
  landmark: string | null;
  categories: string[];
  rating_count: number;
};

export function mapDirectoryVendor(vendor: DirectoryVendorWire): ShopDirectoryVendor {
  return {
    id: vendor.id,
    slug: vendor.slug,
    displayName: vendor.display_name,
    logoUrl: vendor.logo_url,
    coverUrl: vendor.cover_url ?? null,
    preferredBadge: vendor.preferred_badge,
    verified: vendor.verified,
    landmark: vendor.landmark,
    categories: vendor.categories,
    ratingCount: vendor.rating_count,
    foundingShop: vendor.founding_shop === true,
  };
}
