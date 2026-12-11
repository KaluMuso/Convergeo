/** Public vendor trust fields safe to render on /verify (no contacts, KYC docs, or payout data). */

export type PublicVendorTrust = {
  slug: string;
  displayName: string;
  logoUrl: string | null;
  verified: boolean;
  kycTier: number | null;
  joinedAt: string | null;
};

const SLUG_PATTERN = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const HTTPS_CLOUDINARY_LOGO = /^https:\/\/res\.cloudinary\.com\//i;

function isCloudinaryPublicId(value: string): boolean {
  return !value.startsWith("http://") && !value.startsWith("https://");
}

/** Trust-safe logo reference for rendering (Cloudinary id or https res.cloudinary.com URL). */
export function normalizePublicLogoUrl(raw: string | null): string | null {
  if (!raw) return null;
  const trimmed = raw.trim();
  if (!trimmed) return null;
  if (isCloudinaryPublicId(trimmed)) return trimmed;
  if (!HTTPS_CLOUDINARY_LOGO.test(trimmed)) return null;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== "https:" || parsed.username || parsed.password) {
      return null;
    }
    return parsed.href;
  } catch {
    return null;
  }
}

/** CSS-safe `url("…")` value for HTTPS Cloudinary logos (not public ids). */
export function logoBackgroundImageStyle(logoUrl: string): { backgroundImage: string } | null {
  const safe = normalizePublicLogoUrl(logoUrl);
  if (!safe || isCloudinaryPublicId(safe)) return null;
  return { backgroundImage: `url(${JSON.stringify(safe)})` };
}

export function normalizeShopSlug(raw: string | null | undefined): string | null {
  if (typeof raw !== "string") return null;
  const cleaned = raw.trim().toLowerCase();
  if (!cleaned || cleaned.length > 64 || !SLUG_PATTERN.test(cleaned)) {
    return null;
  }
  return cleaned;
}

function readOptionalString(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const trimmed = value.trim();
  return trimmed.length > 0 ? trimmed : null;
}

function readKycTier(value: unknown): number | null {
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  const tier = Math.trunc(value);
  if (tier < 0 || tier > 3) return null;
  return tier;
}

/**
 * Maps the public `GET /directory/{slug}` payload to trust-only fields.
 * Ignores every other property (WhatsApp, locations, listings, business IDs, …).
 */
export function pickPublicVendorTrust(payload: unknown): PublicVendorTrust | null {
  if (!payload || typeof payload !== "object") return null;
  const vendor = (payload as { vendor?: unknown }).vendor;
  if (!vendor || typeof vendor !== "object") return null;

  const row = vendor as Record<string, unknown>;
  const slug = readOptionalString(row.slug);
  const displayName = readOptionalString(row.display_name);
  if (!slug || !displayName) return null;

  return {
    slug,
    displayName,
    logoUrl: normalizePublicLogoUrl(readOptionalString(row.logo_url)),
    verified: row.verified === true,
    kycTier: readKycTier(row.kyc_tier),
    joinedAt: readOptionalString(row.created_at),
  };
}

export type KycLevelKey = "none" | "tier1" | "tier2" | "tier3";

export function kycLevelKey(tier: number | null): KycLevelKey {
  if (tier === null || tier <= 0) return "none";
  if (tier === 1) return "tier1";
  if (tier === 2) return "tier2";
  return "tier3";
}

export function formatJoinedDate(iso: string | null, locale: string): string | null {
  if (!iso) return null;
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  return new Intl.DateTimeFormat(locale, {
    year: "numeric",
    month: "long",
    day: "numeric",
    timeZone: "Africa/Lusaka",
  }).format(date);
}
