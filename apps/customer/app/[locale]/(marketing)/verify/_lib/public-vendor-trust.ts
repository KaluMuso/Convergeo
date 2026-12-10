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
    logoUrl: readOptionalString(row.logo_url),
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
