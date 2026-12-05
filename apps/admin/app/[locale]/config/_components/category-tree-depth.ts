/** Left indent per tree level (px); root rows still get the connector column. */
export const CATEGORY_TREE_LEVEL_INDENT_PX = 22;

export function categoryTreeRowShellClass(depth: number): string {
  const base =
    "flex flex-col gap-2 rounded-md border border-border bg-surface p-3 sm:flex-row sm:items-center sm:justify-between";
  if (depth <= 0) {
    return base;
  }
  return `${base} ml-0 border-l-2 border-muted/50`;
}

export function categoryTreeInsetStyle(depth: number): {
  marginLeft: number;
  paddingLeft?: number;
} {
  if (depth <= 0) {
    return { marginLeft: 0 };
  }
  return {
    marginLeft: depth * CATEGORY_TREE_LEVEL_INDENT_PX,
    paddingLeft: 8,
  };
}
