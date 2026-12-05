import { PageHeader } from "@vergeo/ui/src/page-header";
import { getLocale, getTranslations } from "next-intl/server";

import { CartPageSkeleton } from "../_components/cart/cart-page-skeleton";

/** Paint the cart title while the page segment resolves the full label bundle. */
export default async function CartLoading() {
  const locale = await getLocale();
  const t = await getTranslations({ locale, namespace: "checkout" });

  return (
    <div className="mx-auto min-h-svh w-full max-w-lg px-4 py-6 lg:max-w-5xl">
      <PageHeader
        title={t("cart.title")}
        className="border-0 pb-2"
        data-testid="cart-page-header"
      />
      <CartPageSkeleton omitTitle loadingLabel={t("cart.loading")} />
    </div>
  );
}
