/**
 * Splits "1. Open… 2. Select…" into its steps so they can be shown as a list.
 * Returns null unless the whole text is such a run. Chinese text has no space
 * after its full stop, so that counts as a boundary too.
 */
export function numberedSteps(text: string): string[] | null {
  if (!text.startsWith("1. ")) {
    return null;
  }

  const steps: string[] = [];
  let start = "1. ".length;
  for (let next = 2; ; next += 1) {
    const marker = new RegExp(`(?<=[\\s。])${next}\\. `, "g");
    marker.lastIndex = start;
    const found = marker.exec(text);
    if (!found) {
      break;
    }
    steps.push(text.slice(start, found.index).trim());
    start = found.index + found[0].length;
  }
  steps.push(text.slice(start).trim());

  return steps.length > 1 ? steps : null;
}
