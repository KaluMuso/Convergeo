"use client";

import { useCallback, type ImgHTMLAttributes, type SyntheticEvent } from "react";

/**
 * Marks failed loads with `data-broken="true"` so `base.css` can hide the
 * broken `<img>` glyph and show the neutral `data-image-stage` placeholder.
 */
export function CloudinaryStageImg({ onError, ...rest }: ImgHTMLAttributes<HTMLImageElement>) {
  const handleError = useCallback(
    (event: SyntheticEvent<HTMLImageElement>) => {
      event.currentTarget.dataset.broken = "true";
      onError?.(event);
    },
    [onError],
  );

  return <img {...rest} onError={handleError} />;
}
