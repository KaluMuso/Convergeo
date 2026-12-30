const INVALID_CONTROL =
  'input[aria-invalid="true"], select[aria-invalid="true"], textarea[aria-invalid="true"]';

/** Focus the first invalid control inside `root` and scroll it into view. */
export function focusFirstInvalid(root: ParentNode = document): boolean {
  const field = root.querySelector<HTMLElement>(INVALID_CONTROL);
  if (!field) {
    return false;
  }
  field.focus({ preventScroll: true });
  field.scrollIntoView?.({ block: "center", behavior: "smooth" });
  return true;
}
