import { createApiClient } from "@vergeo/config";

import { getApiBaseUrl } from "../../../../lib/api-base-url";

export type TpinResponse = {
  tpin: string | null;
  tpin_verified_at: string | null;
};

export type SmartInvoiceResponse = {
  order_id: string;
  seller_smart_invoice_no: string | null;
  seller_smart_invoice_no_set_at: string | null;
};

export type TaxIdsClient = {
  getTpin(): Promise<TpinResponse>;
  putTpin(tpin: string | null): Promise<TpinResponse>;
  getSmartInvoiceNo(orderId: string): Promise<SmartInvoiceResponse>;
  putSmartInvoiceNo(
    orderId: string,
    seller_smart_invoice_no: string | null,
  ): Promise<SmartInvoiceResponse>;
};

export function createTaxIdsClient(
  getToken: () => string | null | Promise<string | null>,
): TaxIdsClient {
  const client = createApiClient({ baseUrl: getApiBaseUrl(), getToken });

  return {
    getTpin() {
      return client.request<TpinResponse>("/vendor/profile/tpin");
    },
    putTpin(tpin) {
      return client.request<TpinResponse>("/vendor/profile/tpin", {
        method: "PUT",
        body: JSON.stringify({ tpin: tpin ?? "" }),
      });
    },
    getSmartInvoiceNo(orderId) {
      return client.request<SmartInvoiceResponse>(`/vendor/orders/${orderId}/smart-invoice-no`);
    },
    putSmartInvoiceNo(orderId, seller_smart_invoice_no) {
      return client.request<SmartInvoiceResponse>(`/vendor/orders/${orderId}/smart-invoice-no`, {
        method: "PUT",
        body: JSON.stringify({ seller_smart_invoice_no: seller_smart_invoice_no ?? "" }),
      });
    },
  };
}
