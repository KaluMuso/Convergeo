/**
 * Demo inventory signals for honest disclosure (CUST-HOME-01 / CUST-02 / audit E07).
 * Only label listings when media public IDs prove the `demo/` seed prefix.
 * SAMPLE badges are hidden in production hosts unless explicitly re-enabled.
 */

const STAGING_SYNTHETIC_PREFIX = "staging-synthetic/";

/** Staging seed media — aligned with ``app.services.listings.demo`` (STG-SEED-04). */
export function isStagingSyntheticPublicId(publicId: string | null | undefined): boolean {
  if (!publicId) {
    return false;
  }

  const normalized = publicId.trim().replace(/^\/+/, "").toLowerCase();
  if (normalized.length === 0) {
    return false;
  }

  return (
    normalized.startsWith(STAGING_SYNTHETIC_PREFIX) ||
    normalized.includes(`/${STAGING_SYNTHETIC_PREFIX}`)
  );
}

/**
 * Home-feed cards: synthetic public ids are not uploaded to Cloudinary — omit them
 * so ``ListingGrid`` renders the standard empty-media placeholder (w_360 never requested).
 */
export function feedCardImagePublicId(publicId: string | null | undefined): string | null {
  if (!publicId || isStagingSyntheticPublicId(publicId)) {
    return null;
  }
  const trimmed = publicId.trim();
  return trimmed.length > 0 ? trimmed : null;
}

export function isDemoListingPublicId(publicId: string | null | undefined): boolean {
  if (!publicId) {
    return false;
  }

  const normalized = publicId.trim().replace(/^\/+/, "").toLowerCase();
  if (normalized.length === 0) {
    return false;
  }

  return normalized === "demo" || normalized.startsWith("demo/") || normalized.includes("/demo/");
}

/**
 * Gate for Sample listing badges (audit E07 / §10 P0).
 *
 * - Hidden when `NODE_ENV === "production"` (default prod behaviour).
 * - Hidden when `NEXT_PUBLIC_SHOW_SAMPLE_LISTINGS` is `"0"` / `"false"`.
 * - Shown in development/test, or when the public flag is `"1"` / `"true"`.
 */
export function shouldShowSampleListingBadge(env: NodeJS.ProcessEnv = process.env): boolean {
  const flag = env.NEXT_PUBLIC_SHOW_SAMPLE_LISTINGS?.trim().toLowerCase();
  if (flag === "0" || flag === "false") {
    return false;
  }
  if (flag === "1" || flag === "true") {
    return true;
  }
  return env.NODE_ENV !== "production";
}
