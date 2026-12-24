/** "1 product" / "3 products" from two templates that each hold {count}. Singular only for exactly 1. */
export function formatProductCount(count: number, labels: { one: string; other: string }): string {
  const template = count === 1 ? labels.one : labels.other;
  return template.replace("{count}", String(count));
}

/**
 * Two serialisable templates built from the translated directory plural
 * (`profile.statListingsCount`), so every language keeps its own words.
 */
export function productCountTemplates(format: (count: number) => string): {
  one: string;
  other: string;
} {
  return {
    one: format(1).replace("1", "{count}"),
    other: format(2).replace("2", "{count}"),
  };
}
