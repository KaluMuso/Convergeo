import { CartEmptyTrustList } from "../../_components/cart/cart-empty-trust-list";
import { CartPageSkeleton } from "../../_components/cart/cart-page-skeleton";
import { LazyCartPageView } from "../../_components/cart/lazy-cart-page-view";
import { buildCartPageLabels } from "../_lib/build-cart-page-labels";

type Props = {
  locale: string;
};

/** Heavy checkout label bundle — streamed after the server-painted cart title. */
export async function CartPageLabelsSection({ locale }: Props) {
  const labels = await buildCartPageLabels(locale);
  return (
    <LazyCartPageView
      locale={locale}
      labels={labels}
      fallback={
        <CartPageSkeleton omitTitle trust={<CartEmptyTrustList labels={labels.emptyTrust} />} />
      }
    />
  );
}
