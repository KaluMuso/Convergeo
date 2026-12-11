"use client";

import { useEffect, useRef } from "react";

import { fetchStorefrontConfigClient } from "../../../../../lib/storefront-config";

import { setStoreState, useCartStore } from "./cart-store";
import {
  checkCartReturn,
  type ChangeNotice,
  type CartCheckLine,
  getCartItemCount,
  refreshCart,
} from "./mini-cart-drawer";

const HIDDEN_MIN_MS = 60_000;
const THROTTLE_MS = 30_000;

export function mapCartCheckLinesToNotices(
  lines: CartCheckLine[],
  snapshotByListing: Map<string, { unit_price_ngwee: number; qty: number }>,
): ChangeNotice[] {
  const notices: ChangeNotice[] = [];
  for (const line of lines) {
    if (!line.changed) {
      continue;
    }
    const snap = snapshotByListing.get(line.listing_id);
    const snapshotPrice = snap?.unit_price_ngwee ?? line.current_price_ngwee;
    const requestedQty = snap?.qty ?? 1;
    if (line.listing_status !== "active") {
      notices.push({
        listing_id: line.listing_id,
        kind: "out_of_stock",
        requested_qty: requestedQty,
        available_qty: 0,
        snapshot_price_ngwee: snapshotPrice,
        current_price_ngwee: line.current_price_ngwee,
      });
      continue;
    }
    if (line.stock_available !== null && line.stock_available <= 0) {
      notices.push({
        listing_id: line.listing_id,
        kind: "out_of_stock",
        requested_qty: requestedQty,
        available_qty: 0,
        snapshot_price_ngwee: snapshotPrice,
        current_price_ngwee: line.current_price_ngwee,
      });
      continue;
    }
    if (line.current_price_ngwee !== snapshotPrice) {
      notices.push({
        listing_id: line.listing_id,
        kind: "price_changed",
        requested_qty: requestedQty,
        available_qty: line.stock_available,
        snapshot_price_ngwee: snapshotPrice,
        current_price_ngwee: line.current_price_ngwee,
      });
      continue;
    }
    if (line.stock_available !== null && requestedQty > line.stock_available) {
      notices.push({
        listing_id: line.listing_id,
        kind: "qty_reduced",
        requested_qty: requestedQty,
        available_qty: line.stock_available,
        snapshot_price_ngwee: snapshotPrice,
        current_price_ngwee: line.current_price_ngwee,
      });
    }
  }
  return notices;
}

export function useCartRecheckOnReturn(active: boolean): void {
  const { cart } = useCartStore();
  const hiddenAtRef = useRef<number | null>(null);
  const lastCheckRef = useRef(0);
  const flagRef = useRef<boolean | null>(null);

  useEffect(() => {
    if (!active) {
      return;
    }
    let cancelled = false;

    async function ensureFlag(): Promise<boolean> {
      if (flagRef.current !== null) {
        return flagRef.current;
      }
      const config = await fetchStorefrontConfigClient();
      flagRef.current = config.cartRecheckOnReturn;
      return config.cartRecheckOnReturn;
    }

    async function runCheck(): Promise<void> {
      if (cancelled) {
        return;
      }
      const enabled = await ensureFlag();
      if (!enabled) {
        return;
      }
      const currentCart = cart;
      if (!currentCart || getCartItemCount(currentCart) === 0) {
        return;
      }
      const now = Date.now();
      if (now - lastCheckRef.current < THROTTLE_MS) {
        return;
      }
      lastCheckRef.current = now;
      try {
        const result = await checkCartReturn();
        const snapshot = new Map(
          currentCart.items.map((item) => [
            item.listing_id,
            { unit_price_ngwee: item.unit_price_ngwee, qty: item.qty },
          ]),
        );
        const notices = mapCartCheckLinesToNotices(result.lines, snapshot);
        if (notices.length > 0) {
          setStoreState({ returnRecheckNotices: notices, returnRecheckDismissed: false });
        }
        await refreshCart();
      } catch {
        // Silent on errors (endpoint down / flag off mid-flight).
      }
    }

    function onVisibilityChange() {
      if (document.visibilityState === "hidden") {
        hiddenAtRef.current = Date.now();
        return;
      }
      if (document.visibilityState !== "visible") {
        return;
      }
      const hiddenAt = hiddenAtRef.current;
      hiddenAtRef.current = null;
      if (hiddenAt === null || Date.now() - hiddenAt < HIDDEN_MIN_MS) {
        return;
      }
      void runCheck();
    }

    function onPageShow(event: PageTransitionEvent) {
      if (event.persisted) {
        void runCheck();
      }
    }

    function onOnline() {
      void runCheck();
    }

    document.addEventListener("visibilitychange", onVisibilityChange);
    window.addEventListener("pageshow", onPageShow);
    window.addEventListener("online", onOnline);
    return () => {
      cancelled = true;
      document.removeEventListener("visibilitychange", onVisibilityChange);
      window.removeEventListener("pageshow", onPageShow);
      window.removeEventListener("online", onOnline);
    };
  }, [active, cart]);
}
