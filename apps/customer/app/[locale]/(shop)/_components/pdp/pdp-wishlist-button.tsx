"use client";

import { IconHeart } from "@vergeo/ui/src/icons";
import { emitToastKey } from "@vergeo/ui/src/toast";
import { useSyncExternalStore, useState } from "react";

import { usePilotHideConfig } from "../../../../../lib/pilot-hide-context";
import {
  subscribeWishlist,
  isWishlistedLocal,
  toggleWishlistLocal,
} from "../../../../../lib/wishlist-local";

/** Fire-and-forget server sync: load the engagement client on demand, outside first-load JS. */
function syncWishlistWithServer(): Promise<void> {
  return import("../../../../../lib/engagement-api")
    .then((mod) => mod.syncWishlistWithServer())
    .catch(() => undefined);
}

export type PdpWishlistButtonProps = {
  productId: string;
  productSlug: string;
  addLabel: string;
  removeLabel: string;
  savedAnnounceLabel: string;
};

/**
 * Wishlist toggle for the purchase panel. Local-first; syncs when signed in.
 */
export function PdpWishlistButton({
  productId,
  productSlug,
  addLabel,
  removeLabel,
  savedAnnounceLabel,
}: PdpWishlistButtonProps) {
  const { wishlist: wishlistEnabled } = usePilotHideConfig();
  const saved = useSyncExternalStore(
    subscribeWishlist,
    () => isWishlistedLocal({ productId, slug: productSlug }),
    () => false,
  );
  const [announce, setAnnounce] = useState<string | null>(null);

  if (!wishlistEnabled) {
    return null;
  }

  return (
    <>
      <button
        type="button"
        data-testid="pdp-wishlist-toggle"
        data-wishlisted={saved ? "true" : "false"}
        aria-pressed={saved}
        aria-label={saved ? removeLabel : addLabel}
        onClick={() => {
          const next = toggleWishlistLocal({ productId, slug: productSlug });
          setAnnounce(next ? savedAnnounceLabel : removeLabel);
          emitToastKey(next ? "wishlistAdded" : "wishlistRemoved", {
            type: next ? "success" : "info",
          });
          void syncWishlistWithServer();
        }}
        className="inline-flex min-h-11 min-w-11 items-center justify-center rounded border border-border bg-bg text-text transition-colors hover:bg-surface disabled:opacity-50 motion-reduce:transition-none"
        style={{ borderRadius: "var(--r)" }}
      >
        <IconHeart filled={saved} className={saved ? "text-danger" : "text-text-2"} />
      </button>
      <span className="sr-only" aria-live="polite">
        {announce}
      </span>
    </>
  );
}
