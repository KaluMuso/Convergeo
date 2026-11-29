export const TREE_DEPTH_INDENT_PX = 24;

export function treeDepthStyle(depth: number): { marginLeft: number } {
  return { marginLeft: depth * TREE_DEPTH_INDENT_PX };
}

/** Left rule so nested subcategories read clearly on small screens. */
export function treeNestClass(depth: number): string {
  return depth > 0 ? "border-l-2 border-border/70 pl-3" : "";
}
