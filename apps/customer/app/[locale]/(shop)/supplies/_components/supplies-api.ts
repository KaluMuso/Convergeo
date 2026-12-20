import { createApiClient } from "@vergeo/config";

import { getApiBaseUrl } from "../../../../../lib/api-base-url";

export type SuppliesCatalogItem = {
  id: string;
  title: string;
  product_slug: string | null;
  vendor_name: string;
  vendor_slug?: string | null;
  price_ngwee: number;
  compare_at_ngwee?: number | null;
  condition: string;
  in_stock: boolean;
  image_public_id: string | null;
  rating: number;
  review_count: number;
  moq?: number | null;
  wholesale?: boolean;
  price_tiers?: Array<{ min_qty: number; price_ngwee: number }> | null;
};

export type SuppliesCatalogResponse = {
  items: SuppliesCatalogItem[];
  total: number;
  next_cursor: string | null;
};

export async function fetchSuppliesCatalog(
  accessToken: string,
  limit = 48,
): Promise<SuppliesCatalogResponse | null> {
  const baseUrl = getApiBaseUrl();
  if (!baseUrl) {
    return null;
  }
  const query = new URLSearchParams({ limit: String(limit), sort: "bundle" }).toString();
  const client = createApiClient({
    baseUrl,
    getToken: () => accessToken,
  });
  try {
    return await client.request<SuppliesCatalogResponse>(`/catalog/supplies?${query}`);
  } catch {
    return null;
  }
}
