"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";

import { CategoryTreeEditor } from "./CategoryTreeEditor";
import { TaxonomySlugTreeEditor } from "./TaxonomySlugTreeEditor";

type TabKey = "product" | "service" | "event";

const FOCUS_RING = "focus-visible:outline-none focus-visible:shadow-focusRing";

const TABS: { key: TabKey; testId: string }[] = [
  { key: "product", testId: "category-tab-product" },
  { key: "service", testId: "category-tab-service" },
  { key: "event", testId: "category-tab-event" },
];

export function CategoryConfigTabs() {
  const t = useTranslations("admin.config.categories");
  const [active, setActive] = useState<TabKey>("product");

  return (
    <div className="min-w-0 max-w-full space-y-4">
      <div
        role="tablist"
        aria-label={t("umbrellaTabsLabel")}
        className="admin-segmented max-w-full"
      >
        {TABS.map((tab) => (
          <button
            key={tab.key}
            type="button"
            role="tab"
            aria-selected={active === tab.key}
            data-testid={tab.testId}
            className={`${active === tab.key ? "is-active" : "border border-transparent text-text"} ${FOCUS_RING}`}
            onClick={() => setActive(tab.key)}
          >
            {t(`umbrellaTabs.${tab.key}`)}
          </button>
        ))}
      </div>

      {active === "product" ? <CategoryTreeEditor /> : null}
      {active === "service" ? <TaxonomySlugTreeEditor umbrella="service" /> : null}
      {active === "event" ? <TaxonomySlugTreeEditor umbrella="event" /> : null}
    </div>
  );
}
