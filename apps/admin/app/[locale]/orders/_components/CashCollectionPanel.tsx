"use client";

import { formatK } from "@vergeo/i18n";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { classifyAdminRequestError } from "../../_components/admin-request";
import { ConfirmModal } from "../../_components/ConfirmModal";

import { type OrderDetail, ordersApi } from "./api";

type CashCollectionResponse = {
  collectable_ngwee: number;
  idempotent_replay: boolean;
};

type Props = {
  /** ``finish`` repairs a booking that was started but not completed. */
  mode?: "book" | "finish";
  order: OrderDetail;
  /** Cash the customer handed over, from the dispatch record or the order. */
  amountNgwee: number;
  locale: string;
  onSuccess: () => void;
};

/** Reasons the server gives for cash that cannot be booked yet. */
const BLOCKED_REASONS = [
  "remittance_missing",
  "remittance_amount_differs",
  "no_delivery_record",
] as const;

/**
 * Books the cash of a delivered cash order that has no ledger entry (for example when
 * the shop delivered the order itself). The API call is idempotent: a second press books
 * nothing twice. A rider's cash is not offered until its hand-in is on record; the panel
 * then says why instead of showing the button.
 */
export function CashCollectionPanel({
  mode = "book",
  order,
  amountNgwee,
  locale,
  onSuccess,
}: Props) {
  const t = useTranslations("admin.orders.cashCollection");
  const finishing = mode === "finish";
  const missing = order.cod_booking?.missing ?? [];
  const blocked = finishing ? null : (order.cod_booking?.blocked_reason ?? null);
  const heldByShop = order.cod_booking?.collected_by === "vendor";
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [bookedNgwee, setBookedNgwee] = useState<number | null>(null);

  const close = () => {
    setOpen(false);
    setError(null);
  };

  const submit = async (): Promise<boolean> => {
    setError(null);
    try {
      const result = await ordersApi.request<CashCollectionResponse>(
        `/admin/orders/${order.id}/cod/confirm-collection`,
        { method: "POST", body: JSON.stringify({ note: note.trim() }) },
      );
      setBookedNgwee(result.collectable_ngwee);
      setNote("");
      onSuccess();
      return true;
    } catch (err) {
      const classified = classifyAdminRequestError(err);
      if (classified.kind === "permission") {
        setError(t("permissionDenied"));
      } else {
        // Show the server's real reason; fall back to the generic text only when absent.
        setError(classified.message ?? t("failure"));
      }
      return false;
    }
  };

  return (
    <section
      className="space-y-3 rounded-md border border-warning/50 bg-warning/5 p-4"
      data-testid="cash-collection-panel"
    >
      <h2 className="font-medium text-text">{finishing ? t("finishTitle") : t("title")}</h2>
      <p className="text-sm text-muted">{finishing ? t("finishExplain") : t("explain")}</p>
      {blocked !== null ? (
        <p className="text-sm text-text" data-testid="cash-collection-blocked">
          {t(`blocked.${BLOCKED_REASONS.find((reason) => reason === blocked) ?? "other"}`)}
        </p>
      ) : null}
      {finishing && missing.length > 0 ? (
        <ul className="list-disc pl-5 text-sm text-muted" data-testid="cash-collection-missing">
          {missing.map((part) => (
            <li key={part}>{t(`missing.${part}`)}</li>
          ))}
        </ul>
      ) : null}
      <p
        className="font-mono text-2xl font-semibold text-text"
        data-testid="cash-collection-amount"
      >
        {formatK(amountNgwee, { locale })}
      </p>
      {bookedNgwee !== null ? (
        <p className="text-sm text-success">
          {t("success", { amount: formatK(bookedNgwee, { locale }) })}
        </p>
      ) : null}
      {blocked === null ? (
        <button
          type="button"
          className="inline-flex min-h-11 items-center rounded-md bg-primary px-4 text-sm font-semibold text-[var(--primary-btn-fg)] disabled:opacity-60"
          onClick={() => setOpen(true)}
          disabled={bookedNgwee !== null}
          data-testid="cash-collection-open"
        >
          {finishing ? t("finishButton") : t("button")}
        </button>
      ) : null}

      <ConfirmModal
        open={open}
        title={finishing ? t("finishButton") : t("confirmTitle")}
        confirmLabel={finishing ? t("finishButton") : t("confirm")}
        canConfirm={note.trim().length > 0}
        onConfirm={submit}
        onClose={close}
        error={error}
        data-testid="cash-collection-confirm"
        summary={
          <p>
            {finishing
              ? t("finishSummary")
              : t(heldByShop ? "confirmSummaryShop" : "confirmSummary", {
                  amount: formatK(amountNgwee, { locale }),
                })}
          </p>
        }
      >
        <label className="block space-y-1 text-sm">
          <span className="text-muted">{t("note")}</span>
          <textarea
            className="min-h-20 w-full rounded-md border border-border bg-bg px-3 py-2 text-sm text-text"
            value={note}
            maxLength={2000}
            onChange={(change) => setNote(change.target.value)}
            data-testid="cash-collection-note"
          />
        </label>
      </ConfirmModal>
    </section>
  );
}
