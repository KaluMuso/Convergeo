import { createApiClient } from "@vergeo/config";

import { getApiBaseUrl } from "../../../../../lib/api-base-url";

export type StorefrontCollectionItem = {
  listing_id: string;
  title: string | null;
  price_ngwee: number;
  sort_order: number;
};

export type StorefrontCollection = {
  id: string;
  title: string;
  slug: string;
  sort_order: number;
  status: "active" | "draft";
  items: StorefrontCollectionItem[];
};

const SLUG_PATTERN = /^[a-z0-9-]+$/;

export function slugifyBundleName(name: string): string {
  return name
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 80);
}

export function isValidCollectionSlug(slug: string): boolean {
  return slug.length >= 2 && SLUG_PATTERN.test(slug);
}

export function createCollectionsClient(getToken: () => string | null | Promise<string | null>) {
  const client = createApiClient({ baseUrl: getApiBaseUrl(), getToken });
  return {
    list(): Promise<{ items: StorefrontCollection[] }> {
      return client.request("/vendor/collections");
    },
    create(payload: {
      title: string;
      slug: string;
      status?: "active" | "draft";
    }): Promise<StorefrontCollection> {
      return client.request("/vendor/collections", {
        method: "POST",
        body: JSON.stringify({
          title: payload.title,
          slug: payload.slug,
          status: payload.status ?? "active",
        }),
      });
    },
    setItems(collectionId: string, listingIds: string[]): Promise<{ collection_id: string }> {
      return client.request(`/vendor/collections/${collectionId}/items`, {
        method: "PUT",
        body: JSON.stringify({ listing_ids: listingIds }),
      });
    },
  };
}
