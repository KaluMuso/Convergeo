"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";

import { CategoryTreeEditor } from "./CategoryTreeEditor";
import { TaxonomyTreeEditor, type TaxonomyUmbrellaTab } from "./TaxonomyTreeEditor";

const TABS: TaxonomyUmbrellaTab[] = ["product", "service", "event"];

export function CategoryUmbrellaTabs() {
  const t = useTranslations("admin.config.categories");
  const [active, setActive] = useState<TaxonomyUmbrellaTab>("product");

  return (
    <div className="space-y-4">
      <nav
        aria-label={t("umbrellaNavLabel")}
        className="admin-segmented flex flex-wrap gap-1"
        role="tablist"
      >
        {TABS.map((tab) => {
          const isActive = tab === active;
          return (
            <button
              key={tab}
              type="button"
              role="tab"
              aria-selected={isActive}
              className={isActive ? "is-active" : "border border-transparent text-text"}
              onClick={() => setActive(tab)}
            >
              {t(`umbrellaTabs.${tab}`)}
            </button>
          );
        })}
      </nav>

      {active === "product" ? <CategoryTreeEditor /> : <TaxonomyTreeEditor umbrella={active} />}
    </div>
  );
}
