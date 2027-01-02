import { ApiError } from "@vergeo/config";

import {
  vendorRequestNeverReachedServer,
  vendorSubmitFailureMessage,
  type VendorSubmitFailureLabels,
} from "../../_lib/vendor-submit-failure";

export type VendorOrderActionErrorResult = {
  message: string;
  /** Order state changed on the server; offer refresh. */
  stale: boolean;
};

export function vendorOrderActionError(
  error: unknown,
  labels: VendorSubmitFailureLabels & {
    cashPhoneUnconfirmed: string;
    forbidden: string;
  },
): VendorOrderActionErrorResult {
  if (error instanceof ApiError) {
    if (error.code === "order_invalid_transition") {
      const message =
        labels.translateVendorKey?.("orders.errors.invalidTransition") ?? labels.serverFallback;
      return { message, stale: true };
    }
    if (error.code === "cod_phone_confirm_required") {
      return { message: labels.cashPhoneUnconfirmed, stale: false };
    }
    if (error.status === 403) {
      return { message: labels.forbidden, stale: false };
    }
  }

  const message = vendorSubmitFailureMessage(error, labels);
  return {
    message,
    stale: false,
  };
}

export function orderActionUsedNetworkOnlyBlame(
  error: unknown,
  displayed: string,
  networkCopy: string,
): boolean {
  return vendorRequestNeverReachedServer(error) && displayed === networkCopy;
}
