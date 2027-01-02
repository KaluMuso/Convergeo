import { PageHeader } from "@vergeo/ui/src/page-header";
import { getLocale } from "next-intl/server";

import { CartEmptyTrustList } from "../_components/cart/cart-empty-trust-list";
import { CartPageSkeleton } from "../_components/cart/cart-page-skeleton";
import { OnlinePaymentCopy } from "../_components/cart/cart-store";

import { resolveCartShellCopy } from "./_lib/build-cart-page-labels";

/**
 * Paint the cart title and escrow line while the page segment resolves.
 * Copy is loaded straight from the checkout namespace (the server request
 * context only carries `common`), and matches the page shell so nothing shifts.
 */
export default async function CartLoading() {
  const locale = await getLocale();
  const { title, loading, trust, emptyTrust } = await resolveCartShellCopy(locale);

  return (
    <div className="mx-auto w-full max-w-lg pb-2 pt-3 sm:px-4 sm:pt-6 lg:max-w-5xl lg:pb-6">
      <PageHeader title={title} className="border-0 !pb-2" data-testid="cart-page-header" />
      <OnlinePaymentCopy>
        <p className="mb-4 font-body text-sm text-text" data-testid="cart-escrow-trust">
          {trust}
        </p>
      </OnlinePaymentCopy>
      <CartPageSkeleton
        omitTitle
        loadingLabel={loading}
        trust={<CartEmptyTrustList labels={emptyTrust} />}
      />
    </div>
  );
}
