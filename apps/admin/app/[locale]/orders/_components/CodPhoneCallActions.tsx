"use client";

import { ApiError } from "@vergeo/config";
import { useFormatter, useTranslations } from "next-intl";
import { useEffect, useState } from "react";

import { classifyAdminRequestError } from "../../_components/admin-request";

import { ordersApi } from "./api";

type Calls = { no_answer_count: number; last_no_answer_at: string | null };

const OPEN_STATUSES = new Set(["placed", "confirmed", "processing", "ready"]);

const BUTTON =
  "inline-flex min-h-11 items-center rounded-md border border-border px-4 text-sm font-medium disabled:opacity-60";

/** What else can follow the call: nobody answered, or the confirmation was a mistake. */
export function CodPhoneCallActions({
  orderId,
  status,
  confirmed,
  onChanged,
}: {
  orderId: string;
  status: string;
  confirmed: boolean;
  onChanged: () => void;
}) {
  const t = useTranslations("admin.orders.codPhoneCalls");
  const format = useFormatter();
  const [calls, setCalls] = useState<Calls | null>(null);
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const open = OPEN_STATUSES.has(status);
  const base = `/admin/orders/${orderId}/cod`;

  useEffect(() => {
    if (confirmed || !open) return;
    let current = true;
    ordersApi
      .request<Calls>(`${base}/phone-calls`)
      .then((loaded) => {
        // An answer recorded in the meantime is newer than this first count.
        if (current) setCalls((known) => known ?? loaded);
      })
      .catch(() => {
        // Only a reminder: the call can still be recorded without it.
      });
    return () => {
      current = false;
    };
  }, [base, confirmed, open]);

  if (!open) return null;

  const send = async (path: string, done: (result: Calls) => void) => {
    setBusy(true);
    setError(null);
    try {
      done(await ordersApi.request<Calls>(`${base}/${path}`, { method: "POST", body: "{}" }));
    } catch (err) {
      if (err instanceof ApiError && err.code === "cod_phone_undo_courier_booked") {
        setError(t("courierBooked"));
        return;
      }
      if (err instanceof ApiError && err.code === "cod_phone_confirmed_again") {
        // Ask again before another undo, and load the new confirmation's time.
        setAsking(false);
        setError(t("confirmedAgain"));
        onChanged();
        return;
      }
      if (err instanceof ApiError && err.code === "cod_phone_confirm_own_shop") {
        setError(t("ownShop"));
        return;
      }
      if (err instanceof ApiError && err.code === "cod_phone_confirm_phone_needed") {
        setError(t("phoneNeeded"));
        return;
      }
      const classified = classifyAdminRequestError(err);
      setError(t(classified.kind === "permission" ? "permissionDenied" : "failure"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-2">
      {confirmed ? (
        asking ? (
          <div className="space-y-2">
            <p className="text-sm">{t("undoQuestion")}</p>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                className={BUTTON}
                disabled={busy}
                data-testid="cod-phone-undo-yes"
                onClick={() =>
                  void send("undo-confirm-phone", () => {
                    setAsking(false);
                    onChanged();
                  })
                }
              >
                {t("undoYes")}
              </button>
              <button
                type="button"
                className={BUTTON}
                disabled={busy}
                onClick={() => {
                  setAsking(false);
                  setError(null);
                }}
              >
                {t("undoNo")}
              </button>
            </div>
          </div>
        ) : (
          <button
            type="button"
            className={BUTTON}
            data-testid="cod-phone-undo"
            onClick={() => setAsking(true)}
          >
            {t("undo")}
          </button>
        )
      ) : (
        <>
          <button
            type="button"
            className={BUTTON}
            disabled={busy}
            data-testid="cod-phone-no-answer"
            onClick={() => void send("phone-no-answer", setCalls)}
          >
            {t("noAnswer")}
          </button>
          {calls && calls.no_answer_count > 0 && calls.last_no_answer_at ? (
            <p className="text-sm text-muted" role="status" data-testid="cod-phone-no-answer-count">
              {t("noAnswerCount", {
                count: calls.no_answer_count,
                at: format.dateTime(new Date(calls.last_no_answer_at), {
                  dateStyle: "medium",
                  timeStyle: "short",
                }),
              })}
            </p>
          ) : null}
        </>
      )}
      {error ? (
        <p className="text-sm text-danger" role="alert">
          {error}
        </p>
      ) : null}
    </div>
  );
}
