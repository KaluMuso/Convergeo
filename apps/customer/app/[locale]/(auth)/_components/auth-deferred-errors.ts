/**
 * Gate required-field copy so empty auth forms are not red on first paint.
 * Show a field error only after submit was attempted or the field was blurred.
 */
export function visibleAuthFieldError({
  invalid,
  submitAttempted,
  touched,
  message,
}: {
  invalid: boolean;
  submitAttempted: boolean;
  touched: boolean;
  message: string;
}): string | undefined {
  if (!invalid) return undefined;
  if (submitAttempted || touched) return message;
  return undefined;
}
