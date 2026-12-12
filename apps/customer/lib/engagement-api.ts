/**
 * Authenticated engagement sync helpers (wishlist + recently viewed).
 * Failures are non-blocking — local storage remains the offline source of truth.
 */

import { getApiBaseUrl } from "./api-base-url";
import { listWishlistEntries, replaceWishlistLocal, type WishlistEntry } from "./wishlist-local";

export async function getAccessToken(): Promise<string | null> {
  try {
    const { createBrowserClient } = await import("@vergeo/auth/browser-client");
    const supabase = createBrowserClient();
    const { data } = await supabase.auth.getSession();
    return data.session?.access_token ?? null;
  } catch {
    return null;
  }
}

async function apiRequest<T>(
  path: string,
  init: RequestInit & { token: string },
): Promise<T | null> {
  const { token, ...rest } = init;
  try {
    const response = await fetch(`${getApiBaseUrl().replace(/\/$/, "")}${path}`, {
      ...rest,
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
        ...(rest.headers ?? {}),
      },
    });
    if (!response.ok) {
      return null;
    }
    return (await response.json()) as T;
  } catch {
    return null;
  }
}

type ServerWishlistItem = {
  product_id: string;
  slug: string;
  name: string;
  created_at: string;
};

type ServerWishlistResponse = {
  items: ServerWishlistItem[];
};

/**
 * Merge local wishlist into server on login, then hydrate local from server.
 */
export async function syncWishlistWithServer(): Promise<void> {
  const token = await getAccessToken();
  if (!token) {
    return;
  }

  const local = listWishlistEntries();
  const server = await apiRequest<ServerWishlistResponse>("/account/wishlist", {
    method: "GET",
    token,
  });
  if (!server) {
    return;
  }

  const byProduct = new Map<string, WishlistEntry>();
  for (const item of server.items) {
    if (!item.product_id || !item.slug) {
      continue;
    }
    byProduct.set(item.product_id, {
      productId: item.product_id,
      slug: item.slug,
      savedAt: item.created_at || new Date().toISOString(),
    });
  }
  for (const entry of local) {
    if (entry.productId) {
      if (!byProduct.has(entry.productId)) {
        byProduct.set(entry.productId, entry);
      }
    }
  }

  const productIds = [...byProduct.keys()];
  const put = await apiRequest<ServerWishlistResponse>("/account/wishlist", {
    method: "PUT",
    token,
    body: JSON.stringify({ product_ids: productIds }),
  });
  const source = put?.items ?? server.items;
  replaceWishlistLocal(
    source
      .filter((item) => item.slug)
      .map((item) => ({
        productId: item.product_id,
        slug: item.slug,
        savedAt: item.created_at || new Date().toISOString(),
      })),
  );
}

export async function pushWishlistProductIds(productIds: string[]): Promise<void> {
  const token = await getAccessToken();
  if (!token) {
    return;
  }
  await apiRequest<ServerWishlistResponse>("/account/wishlist", {
    method: "PUT",
    token,
    body: JSON.stringify({ product_ids: productIds }),
  });
}

export async function recordRecentlyViewedOnServer(productId: string): Promise<void> {
  const token = await getAccessToken();
  if (!token || !productId) {
    return;
  }
  await apiRequest("/account/recently-viewed", {
    method: "POST",
    token,
    body: JSON.stringify({ product_id: productId }),
  });
}

/** True when signed in (has a Supabase session token). */
export async function hasCustomerSession(): Promise<boolean> {
  return (await getAccessToken()) !== null;
}

type FollowListResponse = { items: Array<{ vendor_id: string }> };

/** Whether the signed-in customer follows `vendorId`; null when signed out or on error. */
export async function isFollowingVendor(vendorId: string): Promise<boolean | null> {
  const token = await getAccessToken();
  if (!token) {
    return null;
  }
  const data = await apiRequest<FollowListResponse>("/me/follows?limit=50", {
    method: "GET",
    token,
  });
  if (!data) {
    return null;
  }
  return data.items.some((item) => item.vendor_id === vendorId);
}

/** PUT/DELETE /vendors/{id}/follow (204). Returns false on any failure. */
export async function setVendorFollow(vendorId: string, follow: boolean): Promise<boolean> {
  const token = await getAccessToken();
  if (!token) {
    return false;
  }
  try {
    const response = await fetch(
      `${getApiBaseUrl().replace(/\/$/, "")}/vendors/${encodeURIComponent(vendorId)}/follow`,
      {
        method: follow ? "PUT" : "DELETE",
        headers: { Authorization: `Bearer ${token}` },
      },
    );
    return response.ok;
  } catch {
    return false;
  }
}

export type ClipLikeState = { clip_id: string; liked: boolean; like_count: number };

/**
 * POST/DELETE /clips/{id}/like. Liking twice, or removing a like that is not
 * there, is a success on the server. Returns "signed_out" when there is no
 * session (the caller sends the shopper to sign in) and null on any failure.
 */
export async function setClipLike(
  clipId: string,
  like: boolean,
): Promise<ClipLikeState | "signed_out" | null> {
  const token = await getAccessToken();
  if (!token) {
    return "signed_out";
  }
  return apiRequest<ClipLikeState>(`/clips/${encodeURIComponent(clipId)}/like`, {
    method: like ? "POST" : "DELETE",
    token,
  });
}

/**
 * Back-in-stock alert: POST /me/listing-alerts {listing_id, kind:"back_in_stock"}
 * (retention API, 201). Returns "signed_out" when there is no session so the
 * caller can route to login.
 */
export async function subscribePriceDrop(
  listingId: string,
  targetPriceNgwee?: number,
): Promise<"ok" | "signed_out" | "error"> {
  const token = await getAccessToken();
  if (!token) {
    return "signed_out";
  }
  const body: { listing_id: string; kind: "price_drop"; target_price_ngwee?: number } = {
    listing_id: listingId,
    kind: "price_drop",
  };
  if (typeof targetPriceNgwee === "number") {
    body.target_price_ngwee = targetPriceNgwee;
  }
  try {
    const response = await fetch(`${getApiBaseUrl().replace(/\/$/, "")}/me/listing-alerts`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(body),
    });
    return response.ok ? "ok" : "error";
  } catch {
    return "error";
  }
}

export async function subscribeBackInStock(
  listingId: string,
): Promise<"ok" | "signed_out" | "error"> {
  const token = await getAccessToken();
  if (!token) {
    return "signed_out";
  }
  try {
    const response = await fetch(`${getApiBaseUrl().replace(/\/$/, "")}/me/listing-alerts`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ listing_id: listingId, kind: "back_in_stock" }),
    });
    return response.ok ? "ok" : "error";
  } catch {
    return "error";
  }
}

export type ProductQuestion = {
  id: string;
  body: string;
  created_at?: string | null;
  answers: Array<{
    id: string;
    body: string;
    author_role: string;
    vendor_name?: string | null;
  }>;
};

/** Public Q&A list: GET /products/{slug}/questions. null on failure. */
export async function fetchProductQuestions(slug: string): Promise<ProductQuestion[] | null> {
  try {
    const response = await fetch(
      `${getApiBaseUrl().replace(/\/$/, "")}/products/${encodeURIComponent(slug)}/questions?limit=10`,
      { headers: { Accept: "application/json" } },
    );
    if (!response.ok) {
      return null;
    }
    return (await response.json()) as ProductQuestion[];
  } catch {
    return null;
  }
}

/** Ask a question: POST /products/{slug}/questions (signed in). */
export async function askProductQuestion(
  slug: string,
  body: string,
): Promise<"ok" | "signed_out" | "error"> {
  const token = await getAccessToken();
  if (!token) {
    return "signed_out";
  }
  const result = await apiRequest<unknown>(`/products/${encodeURIComponent(slug)}/questions`, {
    method: "POST",
    token,
    body: JSON.stringify({ body }),
  });
  return result === null ? "error" : "ok";
}

/** Save a search: POST /me/saved-searches {query, filters}. */
export async function saveSearch(
  query: string,
  filters: Record<string, string>,
): Promise<"ok" | "signed_out" | "error"> {
  const token = await getAccessToken();
  if (!token) {
    return "signed_out";
  }
  const result = await apiRequest<unknown>("/me/saved-searches", {
    method: "POST",
    token,
    body: JSON.stringify({ query, filters }),
  });
  return result === null ? "error" : "ok";
}

/** /me/follows/feed item (CatalogListingItem subset). */
export type FollowFeedItem = {
  id: string;
  title: string;
  product_slug: string | null;
  vendor_name: string;
  price_ngwee: number;
  compare_at_ngwee?: number | null;
  condition: string;
  in_stock: boolean;
  image_public_id: string | null;
  rating: number;
  review_count: number;
  distance_m: number | null;
  delivery_available?: boolean;
  pickup_available?: boolean;
  fulfilment_mode?: string;
  lead_time_days?: number | null;
};

/** New listings from followed stores. "signed_out" when there is no session. */
export async function fetchFollowFeed(
  offset = 0,
): Promise<{ items: FollowFeedItem[]; next_offset: number | null } | "signed_out" | null> {
  const token = await getAccessToken();
  if (!token) {
    return "signed_out";
  }
  return apiRequest<{ items: FollowFeedItem[]; next_offset: number | null }>(
    `/me/follows/feed?limit=24&offset=${offset}`,
    { method: "GET", token },
  );
}
