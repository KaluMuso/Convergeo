import { fetchPilotHideConfig } from "../../../../../lib/pilot-hide-config";
import { CartEmptyTrustList } from "../../_components/cart/cart-empty-trust-list";
import { CartPageSkeleton } from "../../_components/cart/cart-page-skeleton";
import { LazyCartPageView } from "../../_components/cart/lazy-cart-page-view";
import { buildCartPageLabels } from "../_lib/build-cart-page-labels";

type Props = {
  locale: string;
};

/** Heavy checkout label bundle — streamed after the server-painted cart title. */
export async function CartPageLabelsSection({ locale }: Props) {
  const [labels, pilotHide] = await Promise.all([
    buildCartPageLabels(locale),
    fetchPilotHideConfig(),
  ]);
  return (
    <LazyCartPageView
      locale={locale}
      labels={labels}
      wishlistEnabled={pilotHide.wishlist}
      fallback={
        <CartPageSkeleton omitTitle trust={<CartEmptyTrustList labels={labels.emptyTrust} />} />
      }
    />
  );
}
