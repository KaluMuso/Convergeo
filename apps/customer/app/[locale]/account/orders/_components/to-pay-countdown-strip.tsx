"use client";

import { Countdown, type CountdownLabels } from "@vergeo/ui/src/countdown";
import { glassClass } from "@vergeo/ui/src/glass";

type ToPayCountdownStripProps = {
  payBy: string;
  headline: string;
  countdownLabels: CountdownLabels;
  expiredLabel: string;
};

export function ToPayCountdownStrip({
  payBy,
  headline,
  countdownLabels,
  expiredLabel,
}: ToPayCountdownStripProps) {
  const expired = new Date(payBy).getTime() <= Date.now();

  return (
    <div
      className={`${glassClass("bar")} flex flex-col gap-2 rounded-card px-3 py-3 sm:flex-row sm:items-center sm:justify-between`}
      data-testid="to-pay-countdown-strip"
    >
      <p className="text-sm font-medium text-display-ink">{headline}</p>
      {expired ? (
        <p role="status" className="text-sm font-medium text-danger" data-testid="to-pay-expired">
          {expiredLabel}
        </p>
      ) : (
        <Countdown
          endsAt={payBy}
          labels={countdownLabels}
          className="flex gap-2 text-display-ink"
        />
      )}
    </div>
  );
}
