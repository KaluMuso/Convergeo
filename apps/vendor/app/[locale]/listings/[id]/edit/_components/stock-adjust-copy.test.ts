import { describe, expect, it } from "vitest";

import bem from "../../../../../../../../packages/i18n/messages/bem/vendor.json";
import en from "../../../../../../../../packages/i18n/messages/en/vendor.json";
import fr from "../../../../../../../../packages/i18n/messages/fr/vendor.json";
import nya from "../../../../../../../../packages/i18n/messages/nya/vendor.json";
import zh from "../../../../../../../../packages/i18n/messages/zh/vendor.json";

const locales = { en, bem, nya, fr, zh };

describe("stock adjust copy (#1891)", () => {
  it.each(Object.entries(locales))(
    "%s keeps the step placeholders and drops the jargon",
    (_locale, messages) => {
      const stock = messages.listings.manage.stock;
      expect(stock.units).toContain("{unit}");
      expect(stock.units).toContain("{step}");
      expect(stock.pooled).toContain("{qty}");
      expect(stock.help).not.toMatch(/quantity per tap|Branch provisioning|1000\/1000/i);
      expect(stock.units).not.toMatch(/1000\/1000/);
      expect(stock.pooled.toLowerCase()).not.toContain("pooled");
    },
  );
});
