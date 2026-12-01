"use client";

import { createApiClient } from "@vergeo/config";
import { formatK } from "@vergeo/i18n";
import { useEffect, useState } from "react";

import { resolveApiBaseUrl } from "../../../../../../lib/api-base-url";
import { useSession } from "../../../../../../lib/customer-session";
import { OrderYouSavedLine } from "../../../../_components/order-you-saved-line";

import type { OrderDetail } from "../../_components/orders-api";

type OrderConfirmationSavingsProps = {
  orderId: string;
  locale: string;
  /** ICU message with `{amount}` placeholder, e.g. orders `detail.youSaved`. */
  youSavedLabel: string;
};

/**
 * Loads the placed order once on checkout confirmation and surfaces savings when
 * `discount_ngwee` is present on the order response.
 */
export function OrderConfirmationSavings({
  orderId,
  locale,
  youSavedLabel,
}: OrderConfirmationSavingsProps) {
  const { session, loading: sessionLoading } = useSession();
  const [discountNgwee, setDiscountNgwee] = useState<number | null>(null);

  useEffect(() => {
    if (sessionLoading) {
      return;
    }
    const token = session?.access_token;
    const apiBase = resolveApiBaseUrl();
    if (!token || !apiBase || !orderId) {
      setDiscountNgwee(0);
      return;
    }

    let cancelled = false;
    const client = createApiClient({
      baseUrl: apiBase,
      getToken: () => token,
    });

    void client
      .request<OrderDetail>(`/account/orders/${orderId}`)
      .then((order) => {
        if (!cancelled) {
          const raw = order.discount_ngwee ?? 0;
          setDiscountNgwee(typeof raw === "number" && raw > 0 ? raw : 0);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setDiscountNgwee(0);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [orderId, session?.access_token, sessionLoading]);

  if (discountNgwee === null || discountNgwee <= 0) {
    return null;
  }

  const amount = formatK(discountNgwee, { locale: `${locale}-ZM` });
  const text = youSavedLabel.includes("{amount}")
    ? youSavedLabel.replace("{amount}", amount)
    : youSavedLabel;

  return <OrderYouSavedLine text={text} testId="order-confirmation-you-saved" />;
}
