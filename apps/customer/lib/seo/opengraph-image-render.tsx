import { ImageResponse } from "next/og";

import { resolveOgTagline } from "./og-tagline";
import { normalizeOgImageParams } from "./opengraph-image-params";

export const OPENGRAPH_IMAGE_SIZE = { width: 1200, height: 630 } as const;
export const OPENGRAPH_IMAGE_CONTENT_TYPE = "image/png";
/** Short CDN/browser cache so price changes and hidden items refresh share cards. */
export const OPENGRAPH_IMAGE_CACHE_CONTROL = "public, max-age=300, s-maxage=300";

const COLORS = {
  // Mirrors packages/ui tokens (Copperbelt) — inlined to keep the edge worker tiny.
  bg: "#F7F6F2",
  bg2: "#EEEDE8",
  primary: "#0B5D45",
  primaryTint: "#E3F0EA",
  displayInk: "#0F2A21",
  accent: "#A4501C",
  text2: "#4A5550",
} as const;

export function createOpenGraphImageResponse(
  locale: string,
  raw: { name?: string | null; price?: string | null },
): ImageResponse {
  const { displayName, displayPrice } = normalizeOgImageParams(raw);

  return new ImageResponse(
    <div
      style={{
        width: "100%",
        height: "100%",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
        padding: "64px",
        background: `linear-gradient(135deg, ${COLORS.bg} 0%, ${COLORS.primaryTint} 55%, ${COLORS.bg2} 100%)`,
        color: COLORS.displayInk,
        fontFamily: "ui-sans-serif, system-ui, sans-serif",
      }}
    >
      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: "16px",
          fontSize: 28,
          fontWeight: 700,
          color: COLORS.primary,
        }}
      >
        <div
          style={{
            width: 48,
            height: 48,
            borderRadius: 12,
            background: COLORS.primary,
          }}
        />
        Convergeo
      </div>

      <div
        style={{
          display: "flex",
          flexDirection: "column",
          gap: 20,
          maxWidth: 900,
        }}
      >
        <div
          style={{
            fontSize: 72,
            lineHeight: 1.05,
            color: COLORS.displayInk,
            fontWeight: 700,
          }}
        >
          {displayName}
        </div>
        {displayPrice ? (
          <div
            style={{
              fontSize: 48,
              fontWeight: 700,
              color: COLORS.accent,
              fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
            }}
          >
            {displayPrice}
          </div>
        ) : null}
      </div>

      <div style={{ fontSize: 24, color: COLORS.text2 }}>{resolveOgTagline(locale)}</div>
    </div>,
    {
      ...OPENGRAPH_IMAGE_SIZE,
      headers: {
        "Cache-Control": OPENGRAPH_IMAGE_CACHE_CONTROL,
      },
    },
  );
}
