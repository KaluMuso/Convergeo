type OrderYouSavedLineProps = {
  /** Localised line with the formatted amount already filled in. */
  text: string;
  testId?: string;
};

/**
 * Positive savings callout for order confirmation and order detail when the
 * order API carries `discount_ngwee > 0`. Amount must be formatted with `formatK()`
 * before passing `text`.
 */
export function OrderYouSavedLine({ text, testId = "order-you-saved" }: OrderYouSavedLineProps) {
  return (
    <p
      className="rounded-card border border-success/30 bg-success/5 px-4 py-2.5 font-body text-sm font-semibold text-success"
      data-testid={testId}
      role="status"
    >
      {text}
    </p>
  );
}
