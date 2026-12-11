"use client";

import { formatK } from "@vergeo/i18n";
import { isBelowMoq, lineTotalNgwee, selectUnitPriceNgwee, type PriceTierRow } from "@vergeo/types";
import { glassClass } from "@vergeo/ui/src/glass";
import { useId, useMemo, useState } from "react";

export type SuppliesBulkCalculatorLabels = {
  heading: string;
  qtyLabel: string;
  qtyAria: string;
  unitPrice: string;
  total: string;
  /** Already interpolated with the listing MOQ. Must be a string so the server can pass it. */
  moqError: string;
  addDisabledAria: string;
  addLabel: string;
};

function parseQtyInput(raw: string): number | null {
  const trimmed = raw.trim();
  if (!trimmed) {
    return null;
  }
  if (!/^\d+$/.test(trimmed)) {
    return null;
  }
  const parsed = Number.parseInt(trimmed, 10);
  if (!Number.isSafeInteger(parsed) || parsed < 0) {
    return null;
  }
  return parsed;
}

/**
 * Tiny client island: integer ngwee tier math via shared @vergeo/types helpers.
 * Rendered only for verified business buyers, and only when `supplies_calculator` is on.
 */
export function SuppliesBulkCalculator({
  basePriceNgwee,
  moq,
  priceTiers,
  labels,
}: {
  basePriceNgwee: number;
  moq: number;
  priceTiers: ReadonlyArray<PriceTierRow>;
  labels: SuppliesBulkCalculatorLabels;
}) {
  const inputId = useId();
  const [qtyText, setQtyText] = useState(String(moq > 1 ? moq : 1));

  const parsedQty = parseQtyInput(qtyText);
  const qty = parsedQty ?? 0;
  const belowMoq = isBelowMoq(true, moq, qty);
  const unitNgwee = useMemo(
    () =>
      parsedQty === null || parsedQty <= 0
        ? basePriceNgwee
        : selectUnitPriceNgwee({
            basePriceNgwee,
            wholesale: true,
            qty: parsedQty,
            priceTiers,
          }),
    [basePriceNgwee, parsedQty, priceTiers],
  );
  const totalNgwee = parsedQty && parsedQty > 0 ? lineTotalNgwee(parsedQty, unitNgwee) : 0;

  return (
    <section
      className={`space-y-3 rounded-xl p-4 ${glassClass("card")}`}
      data-testid="supplies-bulk-calculator"
    >
      <h3 className="m-0 text-sm font-semibold text-text">{labels.heading}</h3>
      <div>
        <label htmlFor={inputId} className="block text-sm font-medium text-text">
          {labels.qtyLabel}
        </label>
        <input
          id={inputId}
          type="text"
          inputMode="numeric"
          pattern="[0-9]*"
          autoComplete="off"
          aria-label={labels.qtyAria}
          value={qtyText}
          onChange={(event) => setQtyText(event.target.value)}
          className="mt-1 w-full max-w-[12rem] rounded border border-border bg-bg px-3 py-2 text-base text-text"
          data-testid="supplies-qty-input"
        />
        {belowMoq && parsedQty !== null ? (
          <p className="m-0 mt-1 text-sm text-danger" role="alert" data-testid="supplies-moq-error">
            {labels.moqError}
          </p>
        ) : null}
        <dl className="m-0 mt-3 grid gap-2 text-sm">
          <div className="flex justify-between gap-4">
            <dt className="text-text-2">{labels.unitPrice}</dt>
            <dd className="v-price m-0 font-semibold text-text">{formatK(unitNgwee)}</dd>
          </div>
          <div className="flex justify-between gap-4">
            <dt className="text-text-2">{labels.total}</dt>
            <dd className="v-price m-0 font-semibold text-text">{formatK(totalNgwee)}</dd>
          </div>
        </dl>
        <button
          type="button"
          disabled={belowMoq || parsedQty === null || qty <= 0}
          aria-disabled={belowMoq || parsedQty === null || qty <= 0}
          aria-label={belowMoq ? labels.addDisabledAria : labels.addLabel}
          className="mt-3 inline-flex min-h-11 w-full max-w-xs items-center justify-center rounded bg-primary px-4 text-sm font-semibold text-[var(--primary-btn-fg)] disabled:cursor-not-allowed disabled:opacity-50"
          data-testid="supplies-quote-btn"
        >
          {labels.addLabel}
        </button>
      </div>
    </section>
  );
}
