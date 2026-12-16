"use client";

import { useEffect, useState } from "react";

import { cldLogoUrl } from "./media/cloudinary-url";

import type { CSSProperties } from "react";

export type LogoShape = "round" | "wide";

/** Wide marks (aspect > 1.5) get a rounded rectangle; square or tall get the circle. */
export const WIDE_LOGO_ASPECT = 1.5;
/** Wide frame is 1.75:1 (width = 1.75 x height). */
const WIDE_FRAME_AR = "7:4";

export function logoShapeForAspect(width: number, height: number): LogoShape {
  if (!(width > 0) || !(height > 0)) {
    return "round";
  }
  return width / height > WIDE_LOGO_ASPECT ? "wide" : "round";
}

/** Up to two initials of the shop name, used when there is no logo (or it fails to load). */
export function logoInitials(name: string): string {
  const trimmed = name.trim();
  if (!trimmed) {
    return "?";
  }
  const words = trimmed.split(/\s+/).filter(Boolean);
  const first = (word: string | undefined) => Array.from(word ?? "")[0] ?? "";
  const letters = words.length > 1 ? `${first(words[0])}${first(words[1])}` : first(trimmed);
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
  // c_pad,b_auto at the frame's own aspect: the whole mark, never cropped.
  const url = src
    ? cldLogoUrl(src, {
        width: Math.max(160, size * 3),
        pad: true,
        ar: shape === "wide" ? WIDE_FRAME_AR : "1:1",
      })
    : "";
  const probeUrl = src ? cldLogoUrl(src, { width: 48 }) : "";
  const showImage = Boolean(url) && !failed;

  // The padded rendition is always frame-shaped, so the logo's real aspect comes from
  // a tiny c_limit probe (~1 KB). Until it answers the frame is the circle.
  useEffect(() => {
    if (!probeUrl) {
      return;
    }
    let cancelled = false;
    const probe = new Image();
    probe.onload = () => {
      if (!cancelled && probe.naturalWidth > 0) {
        setShape(logoShapeForAspect(probe.naturalWidth, probe.naturalHeight));
      }
    };
    probe.src = probeUrl;
    return () => {
      cancelled = true;
    };
  }, [probeUrl]);

  const wide = showImage && shape === "wide";
  const frame: CSSProperties = {
    boxSizing: "border-box",
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    flexShrink: 0,
    maxWidth: "100%",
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
          src={url}
          alt=""
          decoding="async"
          loading={priority ? "eager" : "lazy"}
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
