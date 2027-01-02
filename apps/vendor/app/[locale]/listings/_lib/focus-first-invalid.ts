const INVALID_CONTROL =
  'input[aria-invalid="true"], select[aria-invalid="true"], textarea[aria-invalid="true"]';

type FocusFirstInvalidOptions = {
  /** Skip controls that sit inside a matching ancestor (e.g. the stock editor). */
  excludeWithin?: string;
};

/** Focus the first invalid control inside `root` and scroll it into view. */
export function focusFirstInvalid(
  root: ParentNode = document,
  options?: FocusFirstInvalidOptions,
): boolean {
  const fields = root.querySelectorAll<HTMLElement>(INVALID_CONTROL);
  for (const field of fields) {
    if (options?.excludeWithin && field.closest(options.excludeWithin)) {
      continue;
    }
    field.focus({ preventScroll: true });
    field.scrollIntoView?.({ block: "center", behavior: "smooth" });
    return true;
  }
  return false;
}
