/**
 * Authenticated engagement sync helpers (wishlist + recently viewed).
 * Failures are non-blocking — local storage remains the offline source of truth.
 */

import { getApiBaseUrl } from "./api-base-url";
import {
  selectWishlistOwner,
  listWishlistEntries,
  replaceWishlistLocal,
  type WishlistEntry,
} from "./wishlist-local";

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

/** Observe existing session transitions without changing sign-in or cart reconciliation. */
export async function watchWishlistSession() {
  const { customerAuth } = await import("./customer-session");
  const refresh = () => {
    void syncWishlistWithServer();
  };
  const unsubscribe = customerAuth.subscribe(() => {
    const { session, loading, error } = customerAuth.snapshot();
    if (loading || error) return;
    selectWishlistOwner(session?.user.id ?? null);
    refresh();
  });
  refresh();
  window.addEventListener("focus", refresh);
  return () => {
    unsubscribe();
    window.removeEventListener("focus", refresh);
  };
}

// Serialize read/modify/write within this tab. Each run reads the latest local intent.
let pending = Promise.resolve();
export function syncWishlistWithServer(): Promise<void> {
  pending = pending.then(syncOnce).catch(() => undefined);
  return pending;
}

async function resolveProduct(entry: WishlistEntry): Promise<WishlistEntry> {
  if (entry.productId || entry.kind !== "product") return entry;
  try {
    const response = await fetch(getApiBaseUrl() + "/products/" + encodeURIComponent(entry.slug), {
      credentials: "omit",
    });
    if (response.ok) {
      const product = await response.json();
      if (typeof product.id === "string" && product.id) return { ...entry, productId: product.id };
    }
  } catch {
    // Keep missing/offline slugs visible and removable.
  }
  return entry;
}

async function syncOnce() {
  const { createBrowserClient } = await import("@vergeo/auth/browser-client");
  const client = createBrowserClient();
  const {
    data: { session },
    error,
  } = await client.auth.getSession();
  if (error) return;
  selectWishlistOwner(session?.user.id ?? null);
  if (!session) return;
  const token = session.access_token;
  const path = "/account/wishlist";
  const key = "vergeo5:wishlist:baseline:" + session.user.id;
  const baseline = new Set<string>(JSON.parse(localStorage.getItem(key) ?? "[]"));
  const server = await apiRequest<ServerWishlistResponse>(path, {
    method: "GET",
    token,
    cache: "no-store",
  });
  if (!server || !Array.isArray(server.items)) return;
  const original = listWishlistEntries();
  const local = await Promise.all(original.map(resolveProduct));
  const ids = new Set(
    local.flatMap((entry) =>
      entry.kind === "product" && entry.productId ? [entry.productId] : [],
    ),
  );
  // Apply only local changes since the last successful sync to the fresh remote set.
  const remote = new Set(server.items.map((item) => item.product_id));
  const next = new Set([...ids].filter((id) => !baseline.has(id)));
  for (const id of remote) if (!baseline.has(id) || ids.has(id)) next.add(id);
  const changed = next.size !== remote.size || [...next].some((id) => !remote.has(id));
  if ((await client.auth.getSession()).data.session?.access_token !== token) return;
  const result = changed
    ? await apiRequest<ServerWishlistResponse>(path, {
        method: "PUT",
        token,
        body: JSON.stringify({ product_ids: [...next] }),
      })
    : server;
  if (!result || !Array.isArray(result.items)) return;
  localStorage.setItem(key, JSON.stringify(result.items.map((item) => item.product_id)));
  if ((await client.auth.getSession()).data.session?.access_token !== token) return;
  const current = listWishlistEntries();
  // Replay intervening edits over the response, including additions from other phones.
  const removed = new Set(
    local.filter((_, i) => !current.includes(original[i]!)).map((entry) => entry.productId),
  );
  const added = current.filter((entry) => !original.includes(entry));
  const products = result.items
    .filter(
      (item) =>
        item.slug &&
        !removed.has(item.product_id) &&
        !added.some((entry) => entry.productId === item.product_id || entry.slug === item.slug),
    )
    .map((item) => ({
      productId: item.product_id,
      slug: item.slug,
      savedAt: item.created_at,
      kind: "product" as const,
    }));
  replaceWishlistLocal([
    ...added,
    ...local.filter(
      (entry, i) =>
        current.includes(original[i]!) &&
        (!entry.productId || entry.kind !== "product") &&
        !products.some((product) => product.slug === entry.slug),
    ),
    ...products,
  ]);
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

/**
 * Back-in-stock alert: POST /me/listing-alerts {listing_id, kind:"back_in_stock"}
 * (retention API, 201). Returns "signed_out" when there is no session so the
 * caller can route to login.
 */
export async function subscribePriceDrop(
  listingId: string,
  targetPriceNgwee?: number,
): Promise<"ok" | "needs_offers" | "saved" | "signed_out" | "error"> {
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
    if (!response.ok) {
      return "error";
    }
    const saved = (await response.json()) as { price_drop_email_ok?: boolean | null };
    // No clear answer (emails off, older API): say it is saved and promise nothing.
    if (saved.price_drop_email_ok === true) {
      return "ok";
    }
    return saved.price_drop_email_ok === false ? "needs_offers" : "saved";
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

/**
 * Public Q&A list: GET /products/{slug}/questions. null on failure; "disabled" when the
 * `product_questions` flag is OFF (the API answers 404), so the box is hidden entirely.
 */
export async function fetchProductQuestions(
  slug: string,
): Promise<ProductQuestion[] | null | "disabled"> {
  try {
    const response = await fetch(
      `${getApiBaseUrl().replace(/\/$/, "")}/products/${encodeURIComponent(slug)}/questions?limit=10`,
      { headers: { Accept: "application/json" } },
    );
    if (response.status === 404) {
      return "disabled";
    }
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
