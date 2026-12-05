"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";

import { CategoryTreeEditor } from "./CategoryTreeEditor";
import { TaxonomySlugTreeEditor } from "./TaxonomySlugTreeEditor";

type TabKey = "product" | "service" | "event";

const TABS: { key: TabKey; testId: string }[] = [
  { key: "product", testId: "category-tab-product" },
  { key: "service", testId: "category-tab-service" },
  { key: "event", testId: "category-tab-event" },
];

export function CategoryConfigTabs() {
  const t = useTranslations("admin.config.categories");
  const [active, setActive] = useState<TabKey>("product");

  return (
    <div className="space-y-4">
      <div role="tablist" aria-label={t("umbrellaTabsLabel")} className="admin-segmented">
        {TABS.map((tab) => (
          <button
            key={tab.key}
            type="button"
            role="tab"
            aria-selected={active === tab.key}
            data-testid={tab.testId}
            className={active === tab.key ? "is-active" : "border border-transparent text-text"}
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
