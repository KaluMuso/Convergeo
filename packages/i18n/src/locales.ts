export const LOCALES = ["en", "bem", "nya", "fr", "zh", "sw"] as const;

export type Locale = (typeof LOCALES)[number];

export const PUBLIC_LOCALES = ["en", "bem", "nya", "fr"] as const satisfies readonly Locale[];

export type PublicLocale = (typeof PUBLIC_LOCALES)[number];

export const DEFAULT_LOCALE: Locale = "en";

/**
 * Locales that are routable but only offered in language pickers when listed in
 * `NEXT_PUBLIC_EXTRA_LOCALES` (comma separated, e.g. "zh,sw"). Off by default.
 * Missing keys always fall back to English (see request.ts).
 */
export const FLAGGED_LOCALES = ["zh", "sw"] as const satisfies readonly Locale[];

/** Pickers list PUBLIC_LOCALES plus any flagged locale enabled in the environment. */
export function getPickerLocales(
  flag: string | undefined = process.env.NEXT_PUBLIC_EXTRA_LOCALES,
  current?: string,
): Locale[] {
  const enabled = new Set((flag ?? "").split(",").map((s) => s.trim()));
  return LOCALES.filter(
    (code) =>
      (PUBLIC_LOCALES as readonly string[]).includes(code) ||
      ((FLAGGED_LOCALES as readonly string[]).includes(code) && enabled.has(code)) ||
      code === current,
  );
}
