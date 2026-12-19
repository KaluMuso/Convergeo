"use client";

import { getBrowserClient } from "@vergeo/auth/browser-client-lazy";
import { ApiError } from "@vergeo/config";
import { createContext, useContext, useMemo, type ReactNode } from "react";

import { getApiBaseUrl } from "../../../../../lib/api-base-url";
import { customerAuth, getReadyCustomerSession } from "../../../../../lib/customer-session";
import {
  SALE_UNITS,
  type FulfilmentMode,
  type SaleUnit,
  type SaleUnitLabels,
  type LeadTimePhrases,
} from "../sale-quantity";

import { type CartEmptyTrustLabels } from "./cart-empty-trust-list";
import { closeMiniCart, openMiniCart, setStoreState } from "./cart-store";

export {
  CartNavTrigger,
  closeMiniCart,
  getCartItemCount,
  openMiniCart,
  setLastAddedMessage,
  setStoreStateForTests,
  useCartStore,
  type CartNavTriggerProps,
} from "./cart-store";

export type ChangeNoticeKind = "price_changed" | "out_of_stock" | "qty_reduced";

export type ChangeNotice = {
  listing_id: string;
  kind: ChangeNoticeKind;
  requested_qty: number;
  available_qty: number | null;
  snapshot_price_ngwee: number;
  current_price_ngwee: number | null;
};

export type CartLine = {
  id: string;
  listing_id: string;
  vendor_id: string;
  qty: number;
  unit_price_ngwee: number;
  wholesale: boolean;
  moq?: number;
  price_tiers?: Array<{ min_qty: number; price_ngwee: number }> | null;
  line_total_ngwee: number;
  title_override: string | null;
  sale_unit?: SaleUnit;
  unit_step_milli?: number;
  min_steps?: number;
  fulfilment_mode?: FulfilmentMode;
  lead_time_days?: number | null;
  is_rfq_quote?: boolean;
  listing_variant_id?: string | null;
  /** Chosen options, e.g. [{group: "Colour", value: "Red"}]. */
  variant_options?: Array<{ group: string; value: string }>;
  /** W8 offers: total before the offer; absent/null when no offer priced the line. */
  list_line_total_ngwee?: number | null;
  offer_id?: string | null;
};

/** W8 offers: a free gift the pricing engine added (price 0, reference value shown). */
export type CartOfferGift = {
  offer_id: string;
  listing_id: string;
  qty: number;
  title: string | null;
  reference_unit_price_ngwee: number;
};

export type VendorGroup = {
  vendor_id: string;
  /** Present when cart API resolves seller display name (optional). */
  vendor_name?: string | null;
  items: CartLine[];
  subtotal_ngwee: number;
  delivery_eligible: boolean;
  gifts?: CartOfferGift[];
  savings_ngwee?: number;
};

/** Prefer API vendor_name; fall back to truncated vendor_id. */
/** Shop name for a cart group; "" when unknown (never the raw vendor id). */
export function vendorGroupLabel(group: Pick<VendorGroup, "vendor_id" | "vendor_name">): string {
  return group.vendor_name?.trim() ?? "";
}

/** Unified cart: an event-ticket line (its own order and payment rules). */
export type CartTicketLine = {
  id: string;
  item_type: "event_ticket";
  event_id: string;
  event_title: string;
  event_slug?: string | null;
  ticket_type_id: string;
  type_name: string;
  instance_id: string;
  starts_at?: string | null;
  vendor_id: string;
  qty: number;
  unit_price_ngwee: number;
  line_total_ngwee: number;
  list_line_total_ngwee?: number | null;
  offer_id?: string | null;
};

export type CartResponse = {
  cart_id: string;
  items: CartLine[];
  vendor_groups: VendorGroup[];
  /** Products + event tickets, after offers. */
  subtotal_ngwee: number;
  ticket_lines?: CartTicketLine[];
  unavailable_ticket_line_ids?: string[];
  /** Buyer-paid ticket service fee (0 unless the organiser passes it on). */
  platform_fee_ngwee?: number;
  /** False when tickets are in the cart (never cash on delivery). */
  cod_allowed?: boolean;
  /** False while prepaid is closed (pilot cash on delivery only): hide the held-payment ladder. */
  online_payments_open?: boolean;
  conflicts: Array<{
    listing_id: string;
    code: string;
    message_key: string;
    details: Record<string, unknown>;
  }>;
  notices?: ChangeNotice[];
  /** W8 offers: total discount across the cart (0 when `bundles` is off). */
  savings_ngwee?: number;
};

type RevalidateResponse = {
  notices: ChangeNotice[];
  has_changes: boolean;
};

type CartAuth = {
  scope: string;
  token: string | null;
  /** Customer auth transition generation when the identity barrier is active. */
  generation: number | null;
};
type CartRequestContext = CartAuth & {
  apiBaseUrl: string;
  sessionVersion: number;
};

let activeCartScope: string | null = null;
// Once the mounted cart host starts the customer session, every cart request
// takes its identity from the reconciled login transition: writes wait for the
// guest-to-account merge, a failed merge blocks them, and responses that land
// after an identity change are discarded. Before that, a direct session read
// still isolates retry scopes.
let identityBarrier = false;

/** Called by CartHost (view module) during render; see refreshCart barrier. */
export function markIdentityBarrier(): void {
  identityBarrier = true;
}
let cartSessionVersion = 0;
let authReadSequence = 0;
let observedAuthReadSequence = 0;
const GUEST_GENERATION = "vergeo-cart-guest-generation:v2";
let memoryGuestGeneration: number | null = null;

function guestGeneration(): number {
  if (memoryGuestGeneration !== null) return memoryGuestGeneration;
  try {
    const value = Number(sessionStorage.getItem(GUEST_GENERATION) ?? "0");
    memoryGuestGeneration = Number.isSafeInteger(value) && value >= 0 ? value : 0;
  } catch {
    memoryGuestGeneration = 0;
  }
  return memoryGuestGeneration;
}

async function readSessionIdentity(): Promise<{
  session: { access_token: string; user?: { id?: string } } | null;
  generation: number | null;
}> {
  if (identityBarrier) {
    const session = await getReadyCustomerSession();
    const state = customerAuth.snapshot();
    if (
      state.loading ||
      state.error ||
      (state.session?.user.id ?? null) !== (session?.user.id ?? null)
    ) {
      throw new ApiError("cart.auth_transition_pending", "Cart is waiting for sign-in review", {
        status: 409,
      });
    }
    return { session, generation: state.generation };
  }
  const supabase = await getBrowserClient();
  const { data, error } = await supabase.auth.getSession();
  if (error)
    throw new ApiError("network_error", "Cart session unavailable", {
      status: 0,
    });
  return { session: data.session, generation: null };
}

async function readCartAuth(): Promise<CartAuth> {
  const { session, generation } = await readSessionIdentity();
  if (!session) return { scope: `guest:${guestGeneration()}`, token: null, generation };
  const token = session.access_token;
  const userId = session.user?.id;
  if (!token || !userId) {
    throw new ApiError("network_error", "Cart session unavailable", {
      status: 0,
    });
  }
  let sessionId: string | null = null;
  let subject: string | null = null;
  try {
    const encoded = token.split(".")[1]?.replace(/-/g, "+").replace(/_/g, "/") ?? "";
    const claims: unknown = JSON.parse(atob(encoded));
    if (claims && typeof claims === "object" && "sub" in claims && typeof claims.sub === "string") {
      subject = claims.sub;
    }
    if (claims && typeof claims === "object" && "session_id" in claims) {
      const id = claims.session_id;
      if (typeof id === "string" && /^[A-Za-z0-9._:-]{1,128}$/.test(id)) sessionId = id;
    }
  } catch {
    // Opaque/custom tokens are isolated by a fingerprint below, never persisted.
  }
  // This unverified JWT metadata only partitions retry keys. Server token
  // verification and cart ownership remain the authorization authority.
  if (subject !== null && subject !== userId) {
    throw new ApiError("network_error", "Cart session identity unavailable", {
      status: 0,
    });
  }
  if (!sessionId) {
    if (!crypto.subtle) {
      throw new ApiError("network_error", "Cart session identity unavailable", {
        status: 0,
      });
    }
    const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(token));
    sessionId = `token-${Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("")}`;
  }
  return {
    scope: `user:${JSON.stringify([userId, sessionId])}`,
    token,
    generation,
  };
}

function observeCartAuth(auth: CartAuth): CartAuth & { sessionVersion: number } {
  const previous = activeCartScope;
  if (previous !== null && !previous.startsWith("guest:") && auth.scope.startsWith("guest:")) {
    const generation = guestGeneration() + 1;
    memoryGuestGeneration = generation;

    try {
      sessionStorage.setItem(GUEST_GENERATION, String(generation));
    } catch {
      /* Memory state still isolates observed switches. */
    }
  }
  // Guest snapshots never carry an earlier generation back into the store.
  if (auth.token === null) auth = { ...auth, scope: `guest:${guestGeneration()}` };
  if (activeCartScope !== auth.scope) {
    activeCartScope = auth.scope;
    ++cartSessionVersion;
    ++cartMutationVersion;
    if (previous !== null) {
      setStoreState({
        cart: null,
        notices: [],
        loading: true,
        loadError: false,
        lastAddedMessage: null,
      });
    }
  }
  return { ...auth, sessionVersion: cartSessionVersion };
}

async function currentCartAuth(): Promise<CartAuth & { sessionVersion: number }> {
  const sequence = ++authReadSequence;
  const auth = await readCartAuth();
  if (sequence < observedAuthReadSequence) {
    throw new ApiError("cart.session_changed", "Cart session changed during request", {
      status: 0,
    });
  }
  observedAuthReadSequence = sequence;
  return observeCartAuth(auth);
}

async function cartContext(): Promise<CartRequestContext> {
  const apiBaseUrl = getApiBaseUrl();
  if (!apiBaseUrl) {
    throw new ApiError("network_error", "API unavailable", { status: 0 });
  }
  return { ...(await currentCartAuth()), apiBaseUrl };
}

function contextIsCurrent(context: CartRequestContext): boolean {
  return context.scope === activeCartScope && context.sessionVersion === cartSessionVersion;
}

async function currentContextToken(context: CartRequestContext): Promise<string | null> {
  const current = await currentCartAuth();
  if (context.generation !== null && current.generation !== context.generation) {
    throw new ApiError("cart.auth_transition_changed", "Cart identity changed; review your cart", {
      status: 409,
    });
  }
  if (current.scope !== context.scope || !contextIsCurrent(context)) {
    throw new ApiError("cart.session_changed", "Cart session changed during request", {
      status: 0,
    });
  }
  return current.token;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function isNgwee(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
}

function isCartLine(value: unknown): boolean {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.listing_id === "string" &&
    typeof value.vendor_id === "string" &&
    typeof value.qty === "number" &&
    Number.isSafeInteger(value.qty) &&
    value.qty > 0 &&
    isNgwee(value.unit_price_ngwee) &&
    isNgwee(value.line_total_ngwee) &&
    typeof value.wholesale === "boolean" &&
    (value.moq === undefined || (isNgwee(value.moq) && value.moq >= 1)) &&
    (value.price_tiers === undefined ||
      value.price_tiers === null ||
      (Array.isArray(value.price_tiers) &&
        value.price_tiers.every(
          (tier) =>
            isRecord(tier) &&
            isNgwee(tier.min_qty) &&
            tier.min_qty >= 1 &&
            isNgwee(tier.price_ngwee) &&
            tier.price_ngwee >= 1,
        ))) &&
    (value.title_override === null || typeof value.title_override === "string") &&
    (value.sale_unit === undefined || SALE_UNITS.includes(value.sale_unit as SaleUnit)) &&
    (value.unit_step_milli === undefined ||
      (isNgwee(value.unit_step_milli) && value.unit_step_milli > 0)) &&
    (value.min_steps === undefined || (isNgwee(value.min_steps) && value.min_steps > 0)) &&
    (value.fulfilment_mode === undefined ||
      value.fulfilment_mode === "stocked" ||
      value.fulfilment_mode === "made_to_order") &&
    (value.lead_time_days === undefined ||
      value.lead_time_days === null ||
      isNgwee(value.lead_time_days)) &&
    (value.is_rfq_quote === undefined || typeof value.is_rfq_quote === "boolean")
  );
}

function isCartTicketLine(value: unknown): boolean {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.event_title === "string" &&
    typeof value.type_name === "string" &&
    typeof value.qty === "number" &&
    Number.isSafeInteger(value.qty) &&
    value.qty > 0 &&
    isNgwee(value.unit_price_ngwee) &&
    isNgwee(value.line_total_ngwee)
  );
}

function isChangeNotice(value: unknown): boolean {
  return (
    isRecord(value) &&
    typeof value.listing_id === "string" &&
    typeof value.kind === "string" &&
    ["price_changed", "out_of_stock", "qty_reduced"].includes(value.kind) &&
    typeof value.requested_qty === "number" &&
    Number.isSafeInteger(value.requested_qty) &&
    (value.available_qty === null || isNgwee(value.available_qty)) &&
    isNgwee(value.snapshot_price_ngwee) &&
    (value.current_price_ngwee === null || isNgwee(value.current_price_ngwee))
  );
}

function requireCartResponse(value: unknown): void {
  if (
    !isRecord(value) ||
    typeof value.cart_id !== "string" ||
    !value.cart_id ||
    !Array.isArray(value.items) ||
    !value.items.every(isCartLine) ||
    !Array.isArray(value.vendor_groups) ||
    !value.vendor_groups.every(
      (group: unknown) =>
        isRecord(group) &&
        typeof group.vendor_id === "string" &&
        (group.vendor_name === undefined ||
          group.vendor_name === null ||
          typeof group.vendor_name === "string") &&
        Array.isArray(group.items) &&
        group.items.every(isCartLine) &&
        isNgwee(group.subtotal_ngwee) &&
        typeof group.delivery_eligible === "boolean",
    ) ||
    !isNgwee(value.subtotal_ngwee) ||
    !Array.isArray(value.conflicts) ||
    !value.conflicts.every(
      (conflict: unknown) =>
        isRecord(conflict) &&
        typeof conflict.listing_id === "string" &&
        typeof conflict.code === "string" &&
        typeof conflict.message_key === "string" &&
        isRecord(conflict.details),
    ) ||
    (value.notices !== undefined &&
      (!Array.isArray(value.notices) || !value.notices.every(isChangeNotice))) ||
    (value.ticket_lines !== undefined &&
      (!Array.isArray(value.ticket_lines) || !value.ticket_lines.every(isCartTicketLine)))
  ) {
    throw new ApiError("invalid_response", "Cart response was malformed", {
      status: 0,
    });
  }
}

async function cartRequest<T>(
  path: string,
  init: RequestInit = {},
  suppliedContext?: CartRequestContext,
): Promise<T> {
  const context = suppliedContext ?? (await cartContext());
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const token = await currentContextToken(context);
  headers.delete("Authorization");
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  let response: Response;
  try {
    response = await fetch(`${context.apiBaseUrl.replace(/\/$/, "")}${path}`, {
      ...init,
      headers,
      credentials: "include",
    });
  } catch {
    throw new ApiError("network_error", "Network request failed", {
      status: 0,
    });
  }

  const contentType = response.headers.get("content-type") ?? "";
  const isJson = contentType.includes("application/json");
  let payload: unknown;
  try {
    payload = isJson ? await response.json() : null;
  } catch {
    throw new ApiError("invalid_response", "Cart response was malformed", {
      status: 0,
    });
  }

  if (!response.ok) {
    if (
      payload &&
      typeof payload === "object" &&
      "error" in payload &&
      typeof (payload as { error?: { code?: string; message?: string } }).error?.code === "string"
    ) {
      const error = (
        payload as {
          error: { code: string; message: string; request_id?: string };
        }
      ).error;
      throw new ApiError(error.code, error.message, {
        requestId: error.request_id,
        status: response.status,
      });
    }
    throw new ApiError("unknown_error", "Request failed", {
      status: response.status,
    });
  }

  if (path === "/cart" || (path.startsWith("/cart/items") && !path.endsWith("/save-for-later"))) {
    requireCartResponse(payload);
  } else if (path.endsWith("/save-for-later")) {
    requireCartResponse(isRecord(payload) ? payload.cart : null);
    if (
      !isRecord(payload) ||
      ![payload.product_id, payload.product_slug].every(
        (value) => value === undefined || value === null || typeof value === "string",
      )
    ) {
      throw new ApiError("invalid_response", "Cart response was malformed", {
        status: 0,
      });
    }
  }
  await currentContextToken(context);
  return payload as T;
}

async function fetchRevalidateNotices(context?: CartRequestContext): Promise<ChangeNotice[]> {
  try {
    const result = await cartRequest<RevalidateResponse>(
      "/cart/revalidate",
      { method: "POST" },
      context,
    );
    return Array.isArray(result?.notices) && result.notices.every(isChangeNotice)
      ? result.notices
      : [];
  } catch (error) {
    if (error instanceof ApiError && (error.status === 404 || error.status === 405)) {
      return [];
    }
    return [];
  }
}

let cartMutationVersion = 0;
let cartReadVersion = 0;

type PendingCartAdd = { key: string; inFlight: boolean };
const pendingAddKeys = new Map<string, PendingCartAdd[]>();

function pendingCartAdds(slot: string): PendingCartAdd[] {
  const current = pendingAddKeys.get(slot);
  if (current) return current;
  let keys: string[] = [];
  try {
    const saved = sessionStorage.getItem(slot);
    if (saved) {
      try {
        const parsed: unknown = JSON.parse(saved);
        if (Array.isArray(parsed))
          keys = parsed.filter((key): key is string => typeof key === "string");
      } catch {
        // Accept one key written by the earlier single-key client version.
        if (/^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/.test(saved)) keys = [saved];
      }
    }
  } catch {
    // Storage may be disabled; the in-memory queue still covers this page.
  }
  const pending = keys.map((key) => ({ key, inFlight: false }));
  pendingAddKeys.set(slot, pending);
  return pending;
}

function persistCartAdds(slot: string, pending: PendingCartAdd[]) {
  if (pending.length === 0) pendingAddKeys.delete(slot);
  try {
    if (pending.length === 0) sessionStorage.removeItem(slot);
    else sessionStorage.setItem(slot, JSON.stringify(pending.map(({ key }) => key)));
  } catch {
    // The in-memory queue remains available if storage is disabled.
  }
}

async function cartAddKey(
  body: string,
  context: CartRequestContext,
): Promise<{ key: string; slot: string }> {
  // The server scopes claims by cart. A newly issued guest cookie or a
  // guest-to-user merge can change that scope, even if this tab keeps its key.
  const slot = `vergeo-cart-add:v2:${context.scope}:${body}`;
  const pending = pendingCartAdds(slot);
  let operation = pending.find(({ inFlight }) => !inFlight);
  if (!operation) {
    operation = { key: crypto.randomUUID(), inFlight: false };
    pending.push(operation);
  }
  operation.inFlight = true;
  persistCartAdds(slot, pending);
  return { key: operation.key, slot };
}

function settleCartAddKey(slot: string, key: string, definitive: boolean) {
  const pending = pendingCartAdds(slot);
  const operation = pending.find((item) => item.key === key);
  if (!operation) return;
  if (definitive) pending.splice(pending.indexOf(operation), 1);
  else operation.inFlight = false;
  persistCartAdds(slot, pending);
}

let observedGeneration: number | null = null;
let lastReadyUserId: string | null = null;
customerAuth.subscribe(() => {
  if (!identityBarrier) return;
  const state = customerAuth.snapshot();
  if (state.generation !== observedGeneration) {
    observedGeneration = state.generation;
    lastReadyUserId = null;
    setStoreState({
      cart: null,
      notices: [],
      loading: state.loading,
      loadError: Boolean(state.error),
      lastAddedMessage: null,
    });
  }
  if (
    !state.loading &&
    !state.error &&
    state.session &&
    lastReadyUserId !== state.session.user.id
  ) {
    lastReadyUserId = state.session.user.id;
    void refreshCart();
  }
});

export function resetCartClientForTests() {
  identityBarrier = false;
  observedGeneration = null;
  lastReadyUserId = null;
  observedAuthReadSequence = ++authReadSequence;
  ++cartSessionVersion;
  ++cartMutationVersion;
  ++cartReadVersion;
  activeCartScope = null;
  memoryGuestGeneration = null;
  pendingAddKeys.clear();
  inFlightRefresh = null;
}

let inFlightRefresh: {
  key: string;
  promise: Promise<CartResponse | null>;
} | null = null;

/**
 * Shared in-flight refresh: shop header, CartHost and vendor groups all call
 * this on mount. Concurrent calls under the same identity and mutation version
 * join one GET /cart (+ one POST /cart/revalidate) instead of firing three.
 * A mutation or identity change alters the key, so those always refetch.
 */
export async function refreshCart(): Promise<CartResponse | null> {
  const startingSessionVersion = cartSessionVersion;
  let context: CartRequestContext;
  try {
    context = await cartContext();
  } catch {
    if (startingSessionVersion === cartSessionVersion)
      setStoreState({ loading: false, loadError: true });
    return null;
  }
  // Keyed after the context is resolved: resolving a new scope bumps the session
  // and mutation versions, so a key taken earlier would never match later callers.
  const key = `${context.scope}:${context.sessionVersion}:${cartMutationVersion}`;
  if (inFlightRefresh && inFlightRefresh.key === key) return inFlightRefresh.promise;
  const promise = readCart(context).finally(() => {
    if (inFlightRefresh?.promise === promise) inFlightRefresh = null;
  });
  inFlightRefresh = { key, promise };
  return promise;
}

/** Always fetches: used by mutation recovery, which must supersede stale reads. */
async function refreshCartUncached(): Promise<CartResponse | null> {
  const startingSessionVersion = cartSessionVersion;
  let context: CartRequestContext;
  try {
    context = await cartContext();
  } catch {
    if (startingSessionVersion === cartSessionVersion)
      setStoreState({ loading: false, loadError: true });
    return null;
  }
  return readCart(context);
}

async function readCart(context: CartRequestContext): Promise<CartResponse | null> {
  const version = cartMutationVersion;
  const readVersion = ++cartReadVersion;
  setStoreState({ loading: true, loadError: false });
  try {
    const cart = await cartRequest<CartResponse>("/cart", {}, context);
    let notices: ChangeNotice[] =
      cart.notices && cart.notices.length > 0 && cart.notices.every(isChangeNotice)
        ? cart.notices
        : [];

    const publishIfCurrent = (patch: { notices: ChangeNotice[] }) => {
      if (
        contextIsCurrent(context) &&
        version === cartMutationVersion &&
        readVersion === cartReadVersion
      ) {
        setStoreState({
          cart,
          notices: patch.notices,
          loading: false,
          loadError: false,
        });
      }
    };

    publishIfCurrent({ notices });

    if (notices.length === 0) {
      const revalidated = await fetchRevalidateNotices(context);
      publishIfCurrent({ notices: revalidated });
      notices = revalidated;
    }

    return cart;
  } catch {
    if (
      contextIsCurrent(context) &&
      version === cartMutationVersion &&
      readVersion === cartReadVersion
    ) {
      setStoreState({ loading: false, loadError: true });
    }
    return null;
  }
}

function publishCartMutation(
  version: number,
  context: CartRequestContext,
  cart: CartResponse,
  notices: ChangeNotice[],
) {
  if (!contextIsCurrent(context)) return;
  if (version !== cartMutationVersion) {
    // Overlapping mutations can complete out of order. Read the server's final
    // cart instead of publishing an older response over the latest one.
    void refreshCartUncached();
    return;
  }
  // Invalidate reads that started while this mutation was still pending.
  ++cartMutationVersion;
  setStoreState({ cart, notices, loading: false, loadError: false });
}

async function cartMutationRequest<T>(
  path: string,
  init: RequestInit,
  context: CartRequestContext,
): Promise<T> {
  try {
    return await cartRequest<T>(path, init, context);
  } catch (error) {
    // A failed or interrupted mutation may still have reached the server.
    if (contextIsCurrent(context)) {
      ++cartMutationVersion;
      void refreshCartUncached();
    }
    throw error;
  }
}

export type AddCartItemLocationOptions = {
  pickupLocationId?: string;
  fulfilment?: "pickup" | "delivery";
  /** Chosen colour/size variant; required by the API when the listing has options. */
  listingVariantId?: string;
};

/**
 * Add to cart. `clipId` (M17-P05) is optional attribution, not a second cart:
 * the same endpoint, the same payload plus one field, and the server validates
 * the clip before crediting anything — the client cannot mint credit.
 *
 * `locationOptions` is required by the API (cart.pickup_location_required)
 * whenever the listing is branch-tracked — the PDP's branch selector resolves
 * it before calling this (see pdp/use-listing-purchase.ts); every other
 * caller (PLP quick-add, wishlist, clips) omits it unchanged, same as before
 * this option existed.
 */
export async function addCartItem(
  listingId: string,
  qty: number,
  clipId?: string,
  locationOptions?: AddCartItemLocationOptions,
): Promise<CartResponse> {
  const context = await cartContext();
  const version = ++cartMutationVersion;
  const body = JSON.stringify({
    listing_id: listingId,
    qty,
    ...(clipId ? { clip_id: clipId } : {}),
    ...(locationOptions?.pickupLocationId
      ? { pickup_location_id: locationOptions.pickupLocationId }
      : {}),
    ...(locationOptions?.fulfilment ? { fulfilment: locationOptions.fulfilment } : {}),
    ...(locationOptions?.listingVariantId
      ? { listing_variant_id: locationOptions.listingVariantId }
      : {}),
  });
  const { key, slot } = await cartAddKey(body, context);
  let cart: CartResponse;
  try {
    cart = await cartMutationRequest<CartResponse>(
      "/cart/items",
      {
        method: "POST",
        headers: { "Idempotency-Key": key },
        body,
      },
      context,
    );
    settleCartAddKey(slot, key, true);
  } catch (error) {
    // Even a validation response can race a same-key request that committed.
    // Reuse the key until a successful replay confirms this operation's state.
    settleCartAddKey(
      slot,
      key,
      error instanceof ApiError && error.code === "cart.idempotency_mismatch",
    );
    throw error;
  }
  const notices = cart.notices ?? (await fetchRevalidateNotices(context));
  publishCartMutation(version, context, cart, notices);
  return cart;
}

export async function updateCartItemQty(listingId: string, qty: number): Promise<CartResponse> {
  const context = await cartContext();
  const version = ++cartMutationVersion;
  const cart = await cartMutationRequest<CartResponse>(
    `/cart/items/${listingId}`,
    {
      method: "PATCH",
      body: JSON.stringify({ qty }),
    },
    context,
  );
  const notices = cart.notices ?? (await fetchRevalidateNotices(context));
  publishCartMutation(version, context, cart, notices);
  return cart;
}

export async function removeCartItem(listingId: string): Promise<CartResponse> {
  const context = await cartContext();
  const version = ++cartMutationVersion;
  const cart = await cartMutationRequest<CartResponse>(
    `/cart/items/${listingId}`,
    {
      method: "DELETE",
    },
    context,
  );
  const notices = cart.notices ?? (await fetchRevalidateNotices(context));
  publishCartMutation(version, context, cart, notices);
  return cart;
}

/** Remove each unavailable product line; skips ids already gone (idempotent). */
export async function removeUnavailableCartItems(listingIds: string[]): Promise<CartResponse> {
  const unique = [...new Set(listingIds.map((id) => id.trim()).filter(Boolean))];
  if (unique.length === 0) {
    const refreshed = await refreshCart();
    if (!refreshed) {
      throw new ApiError("network_error", "Cart unavailable", { status: 0 });
    }
    return refreshed;
  }
  let last: CartResponse | null = null;
  for (const listingId of unique) {
    try {
      last = await removeCartItem(listingId);
    } catch (error) {
      if (error instanceof ApiError && error.code === "cart.item_not_found") {
        continue;
      }
      throw error;
    }
  }
  if (!last) {
    const refreshed = await refreshCart();
    if (!refreshed) {
      throw new ApiError("network_error", "Cart unavailable", { status: 0 });
    }
    return refreshed;
  }
  return last;
}

/** Unified cart: add (or set the quantity of) an event-ticket line. Signed-in only. */
export async function putCartTicketLine(input: {
  instanceId: string;
  ticketTypeId: string;
  qty: number;
  attendeeNames?: string[];
  eventAccessProof?: string;
}): Promise<CartResponse> {
  const context = await cartContext();
  const version = ++cartMutationVersion;
  const cart = await cartMutationRequest<CartResponse>(
    "/cart/tickets",
    {
      method: "POST",
      body: JSON.stringify({
        instance_id: input.instanceId,
        ticket_type_id: input.ticketTypeId,
        qty: input.qty,
        ...(input.attendeeNames ? { attendee_names: input.attendeeNames } : {}),
        ...(input.eventAccessProof ? { event_access_proof: input.eventAccessProof } : {}),
      }),
    },
    context,
  );
  publishCartMutation(version, context, cart, cart.notices ?? []);
  return cart;
}

export async function removeCartTicketLine(lineId: string): Promise<CartResponse> {
  const context = await cartContext();
  const version = ++cartMutationVersion;
  const cart = await cartMutationRequest<CartResponse>(
    `/cart/tickets/${encodeURIComponent(lineId)}`,
    { method: "DELETE" },
    context,
  );
  publishCartMutation(version, context, cart, cart.notices ?? []);
  return cart;
}

export type SaveForLaterResult = {
  cart: CartResponse;
  product_id: string | null;
  product_slug: string | null;
};

export async function saveCartItemForLater(listingId: string): Promise<SaveForLaterResult> {
  const context = await cartContext();
  const version = ++cartMutationVersion;
  const result = await cartMutationRequest<{
    cart: CartResponse;
    product_id: string | null;
    product_slug: string | null;
  }>(`/cart/items/${listingId}/save-for-later`, { method: "POST" }, context);
  const notices = result.cart.notices ?? (await fetchRevalidateNotices(context));
  publishCartMutation(version, context, result.cart, notices);
  await currentContextToken(context);

  if (result.product_slug) {
    const { upsertWishlistLocal } = await import("../../../../../lib/wishlist-local");
    const { syncWishlistWithServer } = await import("../../../../../lib/engagement-api");
    // Dynamic imports can yield across an observed account/session switch.
    await currentContextToken(context);
    upsertWishlistLocal({
      productId: result.product_id,
      slug: result.product_slug,
    });
    void syncWishlistWithServer();
  }

  return {
    cart: result.cart,
    product_id: result.product_id,
    product_slug: result.product_slug,
  };
}

type CartContextValue = {
  refresh: () => Promise<CartResponse | null>;
  addItem: (listingId: string, qty: number) => Promise<CartResponse>;
  updateQty: (listingId: string, qty: number) => Promise<CartResponse>;
  removeItem: (listingId: string) => Promise<CartResponse>;
  removeUnavailableItems: (listingIds: string[]) => Promise<CartResponse>;
  saveForLater: (listingId: string) => Promise<SaveForLaterResult>;
  openDrawer: () => void;
  closeDrawer: () => void;
};

const CartContext = createContext<CartContextValue | null>(null);

export function CartProvider({ children }: { children: ReactNode }) {
  const value = useMemo<CartContextValue>(
    () => ({
      refresh: refreshCart,
      addItem: addCartItem,
      updateQty: updateCartItemQty,
      removeItem: removeCartItem,
      removeUnavailableItems: removeUnavailableCartItems,
      saveForLater: saveCartItemForLater,
      openDrawer: openMiniCart,
      closeDrawer: closeMiniCart,
    }),
    [],
  );

  return <CartContext.Provider value={value}>{children}</CartContext.Provider>;
}

export function useCartActions(): CartContextValue {
  const context = useContext(CartContext);
  if (!context) {
    return {
      refresh: refreshCart,
      addItem: addCartItem,
      updateQty: updateCartItemQty,
      removeItem: removeCartItem,
      removeUnavailableItems: removeUnavailableCartItems,
      saveForLater: saveCartItemForLater,
      openDrawer: openMiniCart,
      closeDrawer: closeMiniCart,
    };
  }
  return context;
}

export type MiniCartLabels = {
  title: string;
  close: string;
  subtotal: string;
  total: string;
  viewCart: string;
  checkoutCta: string;
  emptyTitle: string;
  emptyBody: string;
  emptyTrust: CartEmptyTrustLabels;
  browseCta: string;
  emptyReturnsCta: string;
  openCart: string;
  loadErrorTitle: string;
  loadErrorBody: string;
  loadErrorRetry: string;
  quantityValue: string;
  saleUnits: SaleUnitLabels;
  madeToOrderLeadTime: string;
  leadTimeWhen?: LeadTimePhrases;
};

export type { CartEmptyTrustLabels } from "./cart-empty-trust-list";
export { CartEmptyTrustList } from "./cart-empty-trust-list";
