"use client";

export const PILOT_ORDER_CAP_NOTICE_ID = "pilot-order-cap-notice";

type Props = {
  message: string;
  /** Override when several notices could coexist (e.g. fulfilment step). */
  id?: string;
};

export function PilotOrderCapNotice({ message, id = PILOT_ORDER_CAP_NOTICE_ID }: Props) {
  return (
    <p
      id={id}
      role="alert"
      aria-live="polite"
      className="rounded border border-warning/40 bg-warning/10 p-3 text-sm text-text"
      data-testid="pilot-order-cap-notice"
    >
      {message}
    </p>
  );
}
