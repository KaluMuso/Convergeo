import Link from "next/link";

type CheckoutEmptyCartProps = {
  locale: string;
  emptyCart: string;
  continueShopping: string;
  returnsCta: string;
};

/** Shown when checkout has no product or ticket lines to buy. */
export function CheckoutEmptyCart({
  locale,
  emptyCart,
  continueShopping,
  returnsCta,
}: CheckoutEmptyCartProps) {
  return (
    <div role="status" className="space-y-3" data-testid="checkout-empty-cart">
      <p className="font-body text-sm text-text">{emptyCart}</p>
      <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center sm:gap-4">
        <Link
          href={`/${locale}`}
          className="inline-flex min-h-11 items-center font-body text-sm font-medium text-primary underline-offset-2 hover:underline"
        >
          {continueShopping}
        </Link>
        <Link
          href={`/${locale}/account/orders?from=returns`}
          className="inline-flex min-h-11 items-center font-body text-sm font-medium text-text underline-offset-2 hover:underline"
          data-testid="checkout-empty-returns-link"
        >
          {returnsCta}
        </Link>
      </div>
    </div>
  );
}
