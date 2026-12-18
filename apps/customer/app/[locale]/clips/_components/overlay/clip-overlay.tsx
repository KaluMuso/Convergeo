"use client";

import { formatK } from "@vergeo/i18n";
import { useTranslations } from "next-intl";
import { useRef, useState } from "react";

import { ProductSheet } from "./product-sheet";

import type { Clip } from "../types";

/**
 * M17-P05 — the shoppable overlay, mounted into M17-P04's marked slot.
 *
 * **Pinned product card (12 Dec 2026, Kuaishou-style).** The chip now shows
 * the first linked product's name and price, so a shopper sees what is for
 * sale and what it costs without opening anything. It stays one button in the
 * bottom strip and opens the same sheet; price comes from the shared
 * `formatK()` on integer ngwee. It stays visible while a clip plays once the
 * player moves into the card (proposal P1); until then the playing video
 * covers it.
 *
 * **Non-obstructive by construction.** The overlay is a single card in the
 * card's bottom strip — it never covers the clip's subject or the play control,
 * and it does not intercept the snap-scroll gesture. The detail lives in a
 * bottom sheet that opens on an explicit tap.
 *
 * **Nothing is re-fetched.** The linked listings are already in the feed payload
 * (M17-P03 validated them server-side as belonging to the clip's vendor), so
 * opening the sheet costs zero requests — which is what keeps M17-P04's ≤150 KB
 * route and ≤5 MB session budgets intact.
 *
 * Opening and closing the sheet changes neither the scroll position nor what is
 * playing: this component owns only its own `open` state, and the feed container
 * continues to own playback.
 */
export function ClipOverlay({ clip, locale }: { clip: Clip; locale: string }) {
  const t = useTranslations("clips");
  const [open, setOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement | null>(null);

  // The first linked product is the one the seller put first; the rest are in
  // the sheet.
  const pinned = clip.listings[0];
  if (!pinned) {
    return null;
  }
  const more = clip.listings.length - 1;

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        onClick={() => setOpen(true)}
        aria-haspopup="dialog"
        aria-expanded={open}
        data-testid="clip-shop-trigger"
        className="tap flex min-h-11 w-full max-w-xs items-center gap-3 rounded-2xl bg-surface/90 px-3 py-2 text-left text-text focus-visible:outline-none focus-visible:shadow-focusRing"
      >
        <span className="min-w-0 flex-1">
          {pinned.title ? (
            <span data-testid="clip-pinned-title" className="block truncate text-sm font-medium">
              {pinned.title}
            </span>
          ) : null}
          <span data-testid="clip-pinned-price" className="block text-sm text-price">
            {formatK(pinned.price_ngwee, { locale })}
          </span>
        </span>
        <span className="shrink-0 rounded-full bg-primary px-3 py-1 text-xs font-medium text-surface">
          {t("overlay.shopThisClip")}
        </span>
        {more > 0 ? (
          <span data-testid="clip-pinned-more" className="shrink-0 text-xs text-muted">
            {t("overlay.moreProducts", { count: more })}
          </span>
        ) : null}
      </button>

      <ProductSheet
        clipId={clip.id}
        listings={clip.listings}
        locale={locale}
        open={open}
        onClose={() => setOpen(false)}
        triggerRef={triggerRef}
      />
    </>
  );
}
