import { loadNamespace } from "@vergeo/i18n";
import { describe, expect, it } from "vitest";

describe("/legal/privacy page copy", () => {
  it.each(["en", "bem", "nya"] as const)("resolves privacy.title for locale %s", async (locale) => {
    const legal = await loadNamespace(locale, "legal");
    const privacy = legal.privacy as { title?: string };
    expect(typeof privacy.title).toBe("string");
    expect(privacy.title!.length).toBeGreaterThan(3);
  });
});
