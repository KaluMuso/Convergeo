import { browseProductGridClass } from "@vergeo/ui/src/browse-grid";

import { SuppliesListingCard, type SuppliesListingCardLabels } from "./supplies-listing-card";

import type { SuppliesCatalogItem } from "./supplies-api";

type SuppliesGridProps = {
  locale: string;
  items: SuppliesCatalogItem[];
  labels: SuppliesListingCardLabels;
};

export function SuppliesGrid({ locale, items, labels }: SuppliesGridProps) {
  return (
    <ul
      data-testid="supplies-grid"
      className={`motion-fade m-0 list-none ${browseProductGridClass} gap-3 p-0 md:gap-4`}
    >
      {items.map((item) => (
        <SuppliesListingCard key={item.id} locale={locale} item={item} labels={labels} />
      ))}
    </ul>
  );
}
