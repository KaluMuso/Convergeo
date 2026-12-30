import { loadNamespace, type Locale } from "@vergeo/i18n";
import { createTranslator, type AbstractIntlMessages } from "next-intl";

export async function resolveOrderDetailShellCopy(locale: string): Promise<{
  back: string;
  loading: string;
}> {
  const ordersMessages = await loadNamespace(locale as Locale, "orders");
  const t = createTranslator({
    locale,
    messages: { orders: ordersMessages } as AbstractIntlMessages,
    namespace: "orders",
  });
  return {
    back: t("detail.back"),
    loading: t("detail.loading"),
  };
}
