import { loadNamespace, type Locale } from "@vergeo/i18n";
import { describe, expect, it } from "vitest";

import { buildToPayLabels } from "./build-to-pay-labels";

import type { AbstractIntlMessages } from "next-intl";

function strings(value: unknown): unknown[] {
  return typeof value === "object" && value !== null
    ? Object.values(value).flatMap(strings)
    : [value];
}

describe("buildToPayLabels", () => {
  it.each(["en", "fr", "zh", "bem", "nya"])(
    "gives real text for every label (%s)",
    async (locale) => {
      const account = (await loadNamespace(locale as Locale, "account")) as AbstractIntlMessages;
      const labels = buildToPayLabels(locale, account);
      for (const label of strings(labels)) {
        // A function can't be passed from a server page to a client component.
        expect(typeof label).toBe("string");
        expect(label).not.toMatch(/^(account\.)?(orders\.)?(toPay\.)?[a-z]+(\.[a-zA-Z]+)+$/);
      }
      expect(labels.within.withinHoursMinutes).toContain("{hours}");
      expect(labels.within.withinHoursMinutes).toContain("{minutes}");
      expect(labels.payWithinAriaLabel).toContain("{time}");
      expect(labels.vendorLine).toContain("{vendor}");
    },
  );
});
