import { deepMergeMessages } from "./deep-merge";
import { stripEnglishPlaceholdersInTree } from "./english-placeholder";
import type { Locale } from "./locales";

type Messages = { [key: string]: string | Messages };

/**
 * Bemba/Nyanja machine drafts (Grok patches) that no native speaker has checked yet.
 * They live in `staging-overlay/{locale}/{namespace}.json`, values keep the "⚠ " prefix,
 * and they are merged over the normal catalog ONLY when the overlay is switched on.
 * Production never loads them.
 */
export const STAGING_OVERLAY_LOCALES: readonly Locale[] = ["bem", "nya"];

/**
 * On only when `NEXT_PUBLIC_I18N_STAGING_OVERLAY=1` AND the deployment is not Vercel production.
 * The second check is a hard stop: setting the flag by mistake on prod does nothing.
 */
export function isStagingOverlayEnabled(
  env: Record<string, string | undefined> = process.env,
): boolean {
  return (
    env.NEXT_PUBLIC_I18N_STAGING_OVERLAY === "1" &&
    env.VERCEL_ENV !== "production"
  );
}

export function overlayAppliesTo(locale: Locale): boolean {
  return STAGING_OVERLAY_LOCALES.includes(locale);
}

/** Merge an already-expanded overlay over a stripped catalog; overlay wins, prefix removed. */
export function applyOverlay(base: Messages, overlay: Messages): Messages {
  return deepMergeMessages(base, stripEnglishPlaceholdersInTree(overlay));
}
