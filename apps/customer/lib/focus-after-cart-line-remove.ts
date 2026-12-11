/**
 * After a cart line is removed, move focus to the next line, previous line, or the
 * empty-state focus target — never leave focus on a detached node.
 */
export function focusAfterCartLineRemove(
  removedLine: HTMLElement | null,
  options?: { emptyFocusSelector?: string },
): void {
  if (!removedLine) {
    return;
  }
  const focusLine = (line: Element): void => {
    const node = line.querySelector<HTMLElement>("[data-cart-line-focus]");
    node?.focus({ preventScroll: false });
  };
  const parent = removedLine.parentElement;
  if (parent) {
    const lines = Array.from(parent.querySelectorAll<HTMLElement>("[data-testid^='cart-line-']"));
    const index = lines.indexOf(removedLine);
    const next = index >= 0 ? (lines[index + 1] ?? lines[index - 1]) : null;
    if (next && next !== removedLine) {
      focusLine(next);
      return;
    }
  }
  const emptySelector = options?.emptyFocusSelector ?? "[data-cart-empty-focus]";
  document.querySelector<HTMLElement>(emptySelector)?.focus({ preventScroll: false });
}
