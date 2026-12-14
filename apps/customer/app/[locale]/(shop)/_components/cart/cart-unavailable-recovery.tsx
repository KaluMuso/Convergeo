"use client";

import { Button } from "@vergeo/ui/src/button";
import { glassClass } from "@vergeo/ui/src/glass";

export type CartUnavailableRecoveryLabels = {
  title: string;
  body: string;
  removeCta: string;
  removingCta: string;
  conflictLine: string;
  conflictLineLabel: string;
};

type CartUnavailableRecoveryProps = {
  labels: CartUnavailableRecoveryLabels;
  conflictOnlyIds: string[];
  removing: boolean;
  onRemoveAll: () => void;
};

export function CartUnavailableRecovery({
  labels,
  conflictOnlyIds,
  removing,
  onRemoveAll,
}: CartUnavailableRecoveryProps) {
  return (
    <section
      className={[
        "flex flex-col gap-3 rounded-xl border border-warning/35 p-4",
        glassClass("strip"),
      ]
        .filter(Boolean)
        .join(" ")}
      data-testid="cart-unavailable-recovery"
      role="region"
      aria-live="polite"
      aria-busy={removing}
      aria-labelledby="cart-unavailable-recovery-title"
    >
      <p
        id="cart-unavailable-recovery-title"
        className="m-0 font-display text-base font-semibold text-text"
      >
        {labels.title}
      </p>
      <p className="m-0 text-sm text-text-2">{labels.body}</p>
      {conflictOnlyIds.length > 0 ? (
        <ul
          className="m-0 flex list-none flex-col gap-2 p-0"
          data-testid="cart-unavailable-conflict-lines"
        >
          {conflictOnlyIds.map((listingId) => (
            <li
              key={listingId}
              className="rounded-lg border border-danger/40 bg-danger/5 px-3 py-2 text-sm text-text"
              data-testid={`cart-unavailable-conflict-${listingId}`}
              data-cart-highlighted="true"
            >
              {labels.conflictLineLabel}
            </li>
          ))}
        </ul>
      ) : null}
      <Button
        type="button"
        variant="primary"
        size="lg"
        className="min-h-11 w-full sm:w-auto"
        loading={removing}
        loadingLabel={labels.removingCta}
        data-testid="cart-remove-unavailable-cta"
        onClick={() => void onRemoveAll()}
      >
        {labels.removeCta}
      </Button>
    </section>
  );
}
