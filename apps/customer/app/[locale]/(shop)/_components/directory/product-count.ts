/** "1 product" / "3 products" from two templates that each hold {count}. Singular only for exactly 1. */
export function formatProductCount(count: number, labels: { one: string; other: string }): string {
  const template = count === 1 ? labels.one : labels.other;
  return template.replace("{count}", String(count));
}
