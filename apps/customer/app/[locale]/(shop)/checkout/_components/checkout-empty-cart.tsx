import Link from "next/link";

type CheckoutEmptyCartProps = {
  locale: string;
  emptyCart: string;
  continueShopping: string;
};

/** Shown when checkout has no product or ticket lines to buy. */
export function CheckoutEmptyCart({ locale, emptyCart, continueShopping }: CheckoutEmptyCartProps) {
  return (
    <div role="status" className="space-y-3" data-testid="checkout-empty-cart">
      <p className="font-body text-sm text-text">{emptyCart}</p>
      <Link
        href={`/${locale}`}
        className="inline-flex min-h-11 items-center font-body text-sm font-medium text-primary underline-offset-2 hover:underline"
      >
        {continueShopping}
      </Link>
    </div>
  );
}
