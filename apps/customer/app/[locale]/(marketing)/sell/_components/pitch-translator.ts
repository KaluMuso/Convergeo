import { DEFAULT_LOCALE, loadNamespace, type Locale } from "@vergeo/i18n";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages } from "next-intl/server";

/** Bem/nya mark unparsed EN copies in JSON; must not appear on the public sell page. */
export const UNTRANSLATED_PITCH_PREFIX = /^⚠\s?/u;

export type PitchTranslator = (key: string, values?: Record<string, string | number>) => string;

type RawPitchTranslator = ReturnType<typeof buildRawPitchTranslator>;

function buildRawPitchTranslator(locale: string, messages: AbstractIntlMessages) {
  return createTranslator({
    locale,
    messages,
    namespace: "vendor.pitch",
  }) as unknown as PitchTranslator;
}

async function loadPitchMessages(locale: Locale): Promise<AbstractIntlMessages> {
  const baseMessages = (await getMessages()) as AbstractIntlMessages;
  const vendorMessages = await loadNamespace(locale, "vendor");
  return { ...baseMessages, vendor: vendorMessages };
}

/** When bem/nya pitch strings are EN passthrough (⚠ prefix), render English without the marker. */
export function resolvePitchTranslation(
  tLocale: RawPitchTranslator,
  tEnglish: RawPitchTranslator,
  key: string,
  values?: Record<string, string | number>,
): string {
  const localized = tLocale(key, values);
  if (!UNTRANSLATED_PITCH_PREFIX.test(localized)) {
    return localized;
  }
  return tEnglish(key, values);
}

export function wrapPitchTranslator(
  locale: string,
  tLocale: RawPitchTranslator,
  tEnglish: RawPitchTranslator,
): PitchTranslator {
  if (locale === DEFAULT_LOCALE) {
    return tLocale;
  }
  return (key, values) => resolvePitchTranslation(tLocale, tEnglish, key, values);
}

export async function getPitchTranslator(locale: string): Promise<PitchTranslator> {
  const resolved = locale as Locale;
  const localizedMessages = await loadPitchMessages(resolved);
  const tLocale = buildRawPitchTranslator(locale, localizedMessages);

  if (locale === DEFAULT_LOCALE) {
    return tLocale;
  }

  const englishMessages = await loadPitchMessages(DEFAULT_LOCALE);
  const tEnglish = buildRawPitchTranslator(DEFAULT_LOCALE, englishMessages);
  return wrapPitchTranslator(locale, tLocale, tEnglish);
}
