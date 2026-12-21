import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { flattenMessages } from "./catalog";
import { ENGLISH_PLACEHOLDER_PREFIX } from "./english-placeholder";
import { clearMessageCache, loadNamespace } from "./request";
import { isStagingOverlayEnabled } from "./staging-overlay";

const root = join(
  fileURLToPath(new URL("../staging-overlay", import.meta.url)),
);
const LOCALES = ["bem", "nya"] as const;

function overlayFiles(locale: (typeof LOCALES)[number]): string[] {
  return readdirSync(join(root, locale)).filter((f) => f.endsWith(".json"));
}

function readOverlay(
  locale: (typeof LOCALES)[number],
  file: string,
): Record<string, string> {
  return JSON.parse(readFileSync(join(root, locale, file), "utf8")) as Record<
    string,
    string
  >;
}

describe("staging overlay switch", () => {
  it("is off by default and on production even if the flag is set", () => {
    expect(isStagingOverlayEnabled({})).toBe(false);
    expect(
      isStagingOverlayEnabled({ NEXT_PUBLIC_I18N_STAGING_OVERLAY: "0" }),
    ).toBe(false);
    expect(
      isStagingOverlayEnabled({
        NEXT_PUBLIC_I18N_STAGING_OVERLAY: "1",
        VERCEL_ENV: "production",
      }),
    ).toBe(false);
    expect(
      isStagingOverlayEnabled({
        NEXT_PUBLIC_I18N_STAGING_OVERLAY: "1",
        VERCEL_ENV: "preview",
      }),
    ).toBe(true);
  });
});

describe("staging overlay content", () => {
  it.each(LOCALES)(
    "%s overlay values keep the ⚠ prefix, never say MoMo, and match English",
    (locale) => {
      expect(overlayFiles(locale).length).toBeGreaterThan(0);
      for (const file of overlayFiles(locale)) {
        const overlay = readOverlay(locale, file);
        const en = flattenMessages(
          JSON.parse(
            readFileSync(join(root, "..", "messages", "en", file), "utf8"),
          ) as Parameters<typeof flattenMessages>[0],
        );
        for (const [key, value] of Object.entries(overlay)) {
          expect(
            value.startsWith(ENGLISH_PLACEHOLDER_PREFIX),
            `${locale}/${file} ${key}`,
          ).toBe(true);
          expect(/momo/i.test(value), `${locale}/${file} ${key}`).toBe(false);
          expect(
            en[key],
            `${locale}/${file} ${key} missing in English`,
          ).toBeDefined();
          const money = (s: string) => s.match(/\bK\d[\d,]*(?:\.\d+)?/g) ?? [];
          expect(money(value).sort(), `${locale}/${file} ${key}`).toEqual(
            money(en[key]!).sort(),
          );
        }
      }
    },
  );
});

describe("loadNamespace with the overlay", () => {
  beforeEach(() => clearMessageCache());
  afterEach(() => {
    vi.unstubAllEnvs();
    clearMessageCache();
  });

  const file = "events.json";
  const [key, draft] = Object.entries(readOverlay("bem", file))[0]!;

  const read = async (): Promise<string | undefined> => {
    const flat = flattenMessages(
      (await loadNamespace("bem", "events")) as Parameters<
        typeof flattenMessages
      >[0],
    );
    return flat[key];
  };

  it("does not load draft text when the flag is off", async () => {
    expect(await read()).not.toBe(
      draft.slice(ENGLISH_PLACEHOLDER_PREFIX.length),
    );
  });

  it("does not load draft text on production even with the flag on", async () => {
    vi.stubEnv("NEXT_PUBLIC_I18N_STAGING_OVERLAY", "1");
    vi.stubEnv("VERCEL_ENV", "production");
    expect(await read()).not.toBe(
      draft.slice(ENGLISH_PLACEHOLDER_PREFIX.length),
    );
  });

  it("loads draft text on staging with the flag on, without the ⚠ prefix", async () => {
    vi.stubEnv("NEXT_PUBLIC_I18N_STAGING_OVERLAY", "1");
    vi.stubEnv("VERCEL_ENV", "preview");
    expect(await read()).toBe(draft.slice(ENGLISH_PLACEHOLDER_PREFIX.length));
  });

  it("never touches English or French", async () => {
    vi.stubEnv("NEXT_PUBLIC_I18N_STAGING_OVERLAY", "1");
    vi.stubEnv("VERCEL_ENV", "preview");
    const fr = await loadNamespace("fr", "events");
    expect(JSON.stringify(fr)).not.toContain(
      draft.slice(ENGLISH_PLACEHOLDER_PREFIX.length),
    );
  });
});
