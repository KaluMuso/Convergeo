"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { cldLogoUrl } from "./media/cloudinary-url";

import type { CSSProperties, SyntheticEvent } from "react";

export type LogoShape = "round" | "wide";

/** Wide marks (aspect > 1.5) get a rounded rectangle; square or tall get the circle. */
export const WIDE_LOGO_ASPECT = 1.5;

export function logoShapeForAspect(width: number, height: number): LogoShape {
  if (!(width > 0) || !(height > 0)) {
    return "round";
  }
  return width / height > WIDE_LOGO_ASPECT ? "wide" : "round";
}

/** First letter of the shop name, used when there is no logo (or it fails to load). */
export function logoInitials(name: string): string {
  const trimmed = name.trim();
  if (!trimmed) {
    return "?";
  }
  const words = trimmed.split(/\s+/).filter(Boolean);
  const letters =
    words.length > 1
      ? `${words[0]?.charAt(0) ?? ""}${words[1]?.charAt(0) ?? ""}`
      : trimmed.charAt(0);
  return letters.toUpperCase();
}

export type VendorLogoProps = {
  /** Cloudinary public id or https URL; empty shows initials. */
  src?: string | null;
  /** Shop name: initials fallback. */
  name: string;
  /** Frame height in px (circle diameter). Default 56. */
  size?: number;
  /** Ring colour around the frame so it can overlap a cover. Default `var(--surface)`. */
  ring?: string;
  priority?: boolean;
  className?: string;
};

/**
 * Shop logo that is never cropped: the whole mark is fitted inside a frame with
 * padding on a neutral token background. Wide logos use a rounded rectangle,
 * square/tall logos the circle, and no logo shows shop initials on a token colour.
 */
export function VendorLogo({
  src,
  name,
  size = 56,
  ring = "var(--surface)",
  priority = false,
  className,
}: VendorLogoProps) {
  const [shape, setShape] = useState<LogoShape>("round");
  const [failed, setFailed] = useState(false);
  const imgRef = useRef<HTMLImageElement>(null);
  const url = src ? cldLogoUrl(src, { width: Math.max(160, size * 3) }) : "";
  const showImage = Boolean(url) && !failed;

  const measure = useCallback((img: HTMLImageElement) => {
    if (img.naturalWidth > 0) {
      setShape(logoShapeForAspect(img.naturalWidth, img.naturalHeight));
    }
  }, []);

  // SSR'd <img> can finish loading before hydration, so onLoad never fires.
  useEffect(() => {
    const img = imgRef.current;
    if (img?.complete) {
      measure(img);
    }
  }, [url, measure]);

  const wide = showImage && shape === "wide";
  const frame: CSSProperties = {
    boxSizing: "border-box",
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    flexShrink: 0,
    overflow: "hidden",
    height: size,
    width: wide ? Math.round(size * 1.75) : size,
    borderRadius: wide ? Math.max(8, Math.round(size * 0.2)) : "50%",
    border: `3px solid ${ring}`,
    background: showImage ? "var(--bg-2)" : "var(--primary-tint)",
    color: "var(--primary-deep, var(--primary))",
    fontWeight: 700,
    fontSize: Math.round(size * 0.34),
  };

  return (
    <span
      className={className}
      style={frame}
      data-logo-shape={wide ? "wide" : "round"}
      data-logo-fallback={showImage ? undefined : "initials"}
    >
      {showImage ? (
        // eslint-disable-next-line @next/next/no-img-element -- Cloudinary/vendor URL, fit inside a token frame.
        <img
          ref={imgRef}
          src={url}
          alt=""
          decoding="async"
          loading={priority ? "eager" : "lazy"}
          onLoad={(event: SyntheticEvent<HTMLImageElement>) => measure(event.currentTarget)}
          onError={() => setFailed(true)}
          style={{
            boxSizing: "border-box",
            width: "100%",
            height: "100%",
            objectFit: "contain",
            transform: "none",
            padding: Math.max(3, Math.round(size * 0.08)),
          }}
        />
      ) : (
        <span aria-hidden>{logoInitials(name)}</span>
      )}
    </span>
  );
}
