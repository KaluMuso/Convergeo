"use client";

import { useLinkStatus } from "next/link";
import { createPortal } from "react-dom";

/**
 * Rendered inside a product card's link. While the product page is loading (the tap has been
 * made but the server has not answered), it leaves a hidden marker in the card, which dims
 * through the `has-[[data-link-pending]]` class on its wrapper, and shows a thin bar across the
 * top of the screen. The bar is drawn on `document.body` so no card stacking context hides it
 * behind the sticky header. Without it a tap
 * on a slow connection shows nothing at all. It leaves the page's own server response (its real
 * 404 and redirect status codes) untouched, unlike a `loading.tsx` file.
 */
export function CardLinkPending() {
  const { pending } = useLinkStatus();
  if (!pending) {
    return null;
  }
  return (
    <>
      <span data-link-pending hidden />
      {createPortal(
        <span
          aria-hidden="true"
          data-testid="card-link-pending"
          className="pointer-events-none fixed inset-x-0 top-0 z-[60] h-1 bg-warning motion-safe:animate-pulse"
        />,
        document.body,
      )}
    </>
  );
}
