import type { CountdownLabels } from "@vergeo/ui/src/countdown";

export type ToPayLabels = {
  emptyTitle: string;
  emptyBody: string;
  countdownHeadline: string;
  countdown: CountdownLabels;
  expired: string;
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
  stickySummary: string;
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
