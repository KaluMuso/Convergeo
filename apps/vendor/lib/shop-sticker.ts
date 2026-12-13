/** Shop window sticker helpers (flag `shop_sticker_qr`). Pure, so they are unit-testable. */

export type StickerSize = "a5" | "a6";

export const STICKER_SIZES: readonly StickerSize[] = ["a5", "a6"];

export const STICKER_UTM_SOURCE = "sticker";

/** Printed stickers always open the English storefront, whatever language the vendor app is in. */
export const STICKER_LOCALE = "en";

export function isStickerSize(value: unknown): value is StickerSize {
  return value === "a5" || value === "a6";
}

/**
 * The URL encoded in the QR: the public storefront plus `utm_source=sticker`, so visits that
 * came from a printed sticker can be told apart in web analytics (no personal data).
 */
export function buildStickerUrl(storefrontUrl: string): string | null {
  let parsed: URL;
  try {
    parsed = new URL(storefrontUrl);
  } catch {
    return null;
  }
  if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
    return null;
  }
  parsed.searchParams.set("utm_source", STICKER_UTM_SOURCE);
  return parsed.toString();
}

/** Human-readable address printed under the QR: no protocol, no `www.`, no query string. */
export function displayStickerAddress(storefrontUrl: string): string | null {
  try {
    const parsed = new URL(storefrontUrl);
    const host = parsed.host.replace(/^www\./, "");
    return `${host}${parsed.pathname}`.replace(/\/+$/, "");
  } catch {
    return null;
  }
}

/** Only a shop that is live and has a slug may print a sticker (demo/suspended shops cannot). */
export function canPrintSticker(profile: { status: string; slug: string }): boolean {
  return profile.status === "active" && profile.slug.trim().length > 0;
}
