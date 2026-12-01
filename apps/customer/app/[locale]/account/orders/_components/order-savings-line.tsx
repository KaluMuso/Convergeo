import { formatK } from "@vergeo/i18n";

type OrderSavingsLineProps = {
  discountNgwee?: number;
  /** Fully localized line, e.g. orders.detail.youSaved with amount via formatK. */
  children: string;
  className?: string;
  testId?: string;
};

/** Positive "You saved …" when the order payload carries a discount amount. */
export function OrderSavingsLine({
  discountNgwee,
  children,
  className = "font-body text-sm font-medium text-success",
  testId = "order-savings-line",
}: OrderSavingsLineProps) {
  if (typeof discountNgwee !== "number" || discountNgwee <= 0) {
    return null;
  }

  return (
    <p className={className} data-testid={testId}>
      {children}
    </p>
  );
}

export function formatOrderSavingsAmount(discountNgwee: number, locale: string): string {
  const amountLocale = locale.includes("-") ? locale : `${locale}-ZM`;
  return formatK(discountNgwee, { locale: amountLocale });
}
