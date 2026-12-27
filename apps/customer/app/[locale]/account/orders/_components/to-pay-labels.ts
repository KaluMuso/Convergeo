import type { PayWithinLabelTemplates } from "./to-pay-utils";

/** Plain strings only: the page passes them from the server to a client component. */
export type ToPayLabels = {
  countdownHeadline: string;
  within: PayWithinLabelTemplates;
  payWithinAriaLabel: string;
  priceTotal: string;
  vendorLine: string;
  itemCount: string;
  viewOrder: string;
  phoneLabel: string;
  phoneHelp: string;
  phonePlaceholder: string;
  networkLegend: string;
  railMtn: string;
  railAirtel: string;
  payAll: string;
  payOne: string;
  paying: string;
  inProgress: string;
  cancelPrompt: string;
  cancelConfirmTitle: string;
  cancelConfirmBody: string;
  cancelConfirmAction: string;
  cancelConfirmDismiss: string;
  cancelling: string;
  cancelError: string;
  cancelCollected: string;
  errors: {
    invalidPhone: string;
    railMismatch: string;
    railZamtel: string;
    inFlight: string;
    generic: string;
  };
};
