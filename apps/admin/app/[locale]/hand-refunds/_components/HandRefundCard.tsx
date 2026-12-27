"use client";

import { ApiError } from "@vergeo/config";
import { formatK } from "@vergeo/i18n";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";

import { kwachaToNgwee } from "../../../../lib/kwacha-input";
import { ConfirmModal } from "../../_components/ConfirmModal";

import { type HandRefundBody, type HandRefundItem, handRefundsApi } from "./api";

const MOMO_PLACEHOLDER = String.fromCharCode(43) + "260971234567";
const MOMO_PATTERN = /^\+260\d{9}$/;

/** Integer ngwee as an editable Kwacha string ("12.50"), no float math. */
export function ngweeToKwachaInput(ngwee: number): string {
  return `${Math.floor(ngwee / 100)}.${String(ngwee % 100).padStart(2, "0")}`;
}

function todayIso(): string {
  const now = new Date();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${now.getFullYear()}-${month}-${day}`;
}

type HandRefundCardProps = {
  item: HandRefundItem;
  onRecorded: (id: string) => void;
  onCancelled: (id: string) => void;
};

export function HandRefundCard({ item, onRecorded, onCancelled }: HandRefundCardProps) {
  const t = useTranslations("admin.handRefunds");
  const locale = useLocale();
  const [today] = useState(todayIso);
  const [amount, setAmount] = useState(() => ngweeToKwachaInput(item.refund_ngwee));
  const [date, setDate] = useState(today);
  const [momo, setMomo] = useState("");
  const [reference, setReference] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [serverError, setServerError] = useState<string | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const [cancelReason, setCancelReason] = useState("");
  const [cancelError, setCancelError] = useState<string | null>(null);

  const amountNgwee = kwachaToNgwee(amount);

  const validate = (): string | null => {
    if (amountNgwee === null) return t("form.amountInvalid");
    if (amountNgwee > item.refund_ngwee) {
      return t("form.amountTooHigh", { max: formatK(item.refund_ngwee) });
    }
    if (!date || date > today) return t("form.dateInvalid");
    if (!MOMO_PATTERN.test(momo.trim())) return t("form.momoInvalid");
    const ref = reference.trim();
    if (!/[A-Za-z0-9]/.test(ref) || ref.length > 120) return t("form.referenceInvalid");
    return null;
  };

  const review = () => {
    const problem = validate();
    setFormError(problem);
    setServerError(null);
    if (!problem) setConfirming(true);
  };

  const record = async (): Promise<boolean> => {
    if (amountNgwee === null) return false;
    setServerError(null);
    const body: HandRefundBody = {
      amount_ngwee: amountNgwee,
      reference: reference.trim(),
      refunded_on: date,
      momo_number: momo.trim(),
    };
    try {
      await handRefundsApi.request(`/admin/returns/${item.id}/hand-refund`, {
        method: "POST",
        body: JSON.stringify(body),
      });
      onRecorded(item.id);
      return true;
    } catch (err) {
      // Show the server's own reason (payouts off, no paying number, already recorded...).
      setServerError(err instanceof ApiError && err.message ? err.message : t("form.failure"));
      return false;
    }
  };

  const cancel = async (): Promise<boolean> => {
    setCancelError(null);
    try {
      await handRefundsApi.request(`/admin/returns/${item.id}/cancel-hand-refund`, {
        method: "POST",
        body: JSON.stringify({ reason: cancelReason.trim() }),
      });
      onCancelled(item.id);
      return true;
    } catch (err) {
      setCancelError(err instanceof ApiError && err.message ? err.message : t("cancel.failure"));
      return false;
    }
  };

  const fieldClass = "min-h-11 w-full rounded-md border border-border px-3 text-sm";

  return (
    <article
      className="space-y-3 rounded-md border border-border p-4"
      data-testid={`hand-refund-${item.id}`}
    >
      <header className="space-y-1">
        <h2 className="text-sm font-semibold text-text">
          {item.item_title ?? t("itemFallback")} · {t("qty", { qty: item.item_qty })}
        </h2>
        {/* The order page shows who the buyer is and how to reach them. */}
        <Link
          href={`/${locale}/orders/${item.order_id}`}
          className="inline-flex min-h-11 items-center text-sm font-medium text-primary underline-offset-2 hover:underline"
        >
          {t("order", { id: item.order_id.slice(0, 8).toUpperCase() })}
        </Link>
        <p className="text-sm text-text">
          {t("amountToPay")}{" "}
          <span className="font-mono font-semibold" data-testid="hand-refund-amount">
            {formatK(item.refund_ngwee)}
          </span>
        </p>
      </header>

      <form
        className="space-y-3"
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          review();
        }}
      >
        <label className="block space-y-1 text-sm">
          <span>{t("form.amount")}</span>
          <input
            className={fieldClass}
            inputMode="decimal"
            value={amount}
            onChange={(event) => setAmount(event.target.value)}
          />
        </label>
        <label className="block space-y-1 text-sm">
          <span>{t("form.date")}</span>
          <input
            className={fieldClass}
            type="date"
            max={today}
            value={date}
            onChange={(event) => setDate(event.target.value)}
          />
        </label>
        <label className="block space-y-1 text-sm">
          <span>{t("form.momo")}</span>
          <input
            className={fieldClass}
            inputMode="tel"
            placeholder={MOMO_PLACEHOLDER}
            value={momo}
            onChange={(event) => setMomo(event.target.value)}
          />
        </label>
        <label className="block space-y-1 text-sm">
          <span>{t("form.reference")}</span>
          <input
            className={fieldClass}
            maxLength={120}
            value={reference}
            onChange={(event) => setReference(event.target.value)}
          />
        </label>
        {formError ? (
          <p role="alert" className="text-sm text-danger">
            {formError}
          </p>
        ) : null}
        <button
          type="submit"
          className="inline-flex min-h-11 w-full items-center justify-center rounded-md bg-primary px-4 text-sm font-semibold text-[var(--primary-btn-fg)]"
        >
          {t("form.review")}
        </button>
      </form>

      <button
        type="button"
        data-testid={`hand-refund-cancel-${item.id}`}
        className="inline-flex min-h-11 w-full items-center justify-center rounded-md border border-border px-4 text-sm text-text"
        onClick={() => {
          setCancelError(null);
          setCancelling(true);
        }}
      >
        {t("cancel.button")}
      </button>

      <ConfirmModal
        open={cancelling}
        title={t("cancel.title")}
        summary={t("cancel.summary")}
        confirmLabel={t("cancel.confirm")}
        destructive
        canConfirm={cancelReason.trim().length > 0}
        onConfirm={cancel}
        onClose={() => setCancelling(false)}
        error={cancelError}
        data-testid={`hand-refund-cancel-confirm-${item.id}`}
      >
        <label className="block space-y-1 text-sm">
          <span>{t("cancel.reason")}</span>
          <input
            className={fieldClass}
            maxLength={500}
            value={cancelReason}
            onChange={(event) => setCancelReason(event.target.value)}
          />
        </label>
      </ConfirmModal>

      <ConfirmModal
        open={confirming}
        title={t("confirm.title")}
        summary={t("confirm.summary", {
          amount: formatK(amountNgwee ?? 0),
          momo: momo.trim(),
        })}
        confirmLabel={t("confirm.confirm")}
        onConfirm={record}
        onClose={() => setConfirming(false)}
        error={serverError}
        data-testid={`hand-refund-confirm-${item.id}`}
      />
    </article>
  );
}
