import { LazyCartPageView } from "../../_components/cart/lazy-cart-page-view";
import { buildCartPageLabels } from "../_lib/build-cart-page-labels";

type Props = {
  locale: string;
};

/** Heavy checkout label bundle — streamed after the server-painted cart title. */
export async function CartPageLabelsSection({ locale }: Props) {
  const labels = await buildCartPageLabels(locale);
  return <LazyCartPageView locale={locale} labels={labels} />;
}
