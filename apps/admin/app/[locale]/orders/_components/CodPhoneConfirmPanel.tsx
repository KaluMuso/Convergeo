"use client";

import { ApiError } from "@vergeo/config";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { useAdminPermissions } from "../../../../lib/roles-api";
import { classifyAdminRequestError } from "../../_components/admin-request";

import { type OrderDetail, ordersApi } from "./api";
import { CodPhoneCallActions } from "./CodPhoneCallActions";

type Props = {
  order: OrderDetail;
  onConfirmed: () => void;
};

function canRecordCodPhoneConfirm(permissions: ReturnType<typeof useAdminPermissions>): boolean {
  if (!permissions) return false;
  if (permissions.unrestricted) return true;
  return (
    permissions.permissions.includes("logistics.manage") ||
    permissions.permissions.includes("finance.operate")
  );
}

export function CodPhoneConfirmPanel({ order, onConfirmed }: Props) {
  const t = useTranslations("admin.orders.codPhoneConfirm");
  const format = useFormatter();
  const permissions = useAdminPermissions();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  if (!order.cod) return null;

  const confirmedAt = order.cod_phone_confirmed_at;
  const checkoutPhone = order.checkout_contact_phone ?? null;
  const canConfirm = canRecordCodPhoneConfirm(permissions);

  const confirm = async () => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await ordersApi.request(`/admin/orders/${order.id}/cod/confirm-phone`, {
        method: "POST",
        body: JSON.stringify({}),
      });
      setNotice(t("success"));
      onConfirmed();
    } catch (err) {
      if (err instanceof ApiError && err.code === "cod_phone_confirm_not_applicable") {
        setError(t("notApplicable"));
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
      setError(classified.kind === "permission" ? t("permissionDenied") : t("failure"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="space-y-2 rounded-md border border-border bg-bg p-3"
      data-testid="cod-phone-confirm"
    >
      <p className="text-xs font-medium text-muted">{t("title")}</p>
      {!confirmedAt && canConfirm ? (
        <p className="text-sm" data-testid="cod-checkout-phone">
          {checkoutPhone ? (
            <>
              <span className="text-muted">{t("checkoutPhoneLabel")}: </span>
              <a href={`tel:${checkoutPhone}`} className="font-medium text-primary underline">
                {checkoutPhone}
              </a>
            </>
          ) : (
            <span className="text-muted">{t("checkoutPhoneMissing")}</span>
          )}
        </p>
      ) : null}
      {confirmedAt ? (
        <p className="text-sm text-success" data-testid="cod-phone-confirmed-at">
          {t("confirmed", {
            at: format.dateTime(new Date(confirmedAt), {
              dateStyle: "medium",
              timeStyle: "short",
            }),
          })}
        </p>
      ) : (
        <>
          <p className="text-sm text-warning">{t("pending")}</p>
          {canConfirm ? (
            <button
              type="button"
              className="inline-flex min-h-11 items-center rounded-md bg-primary px-4 text-sm font-medium text-[var(--primary-btn-fg)] disabled:opacity-60"
              disabled={busy}
              data-testid="cod-phone-confirm-button"
              onClick={() => void confirm()}
            >
              {busy ? t("confirming") : t("confirmButton")}
            </button>
          ) : null}
        </>
      )}
      {canConfirm ? (
        <CodPhoneCallActions
          key={confirmedAt ? "confirmed" : "pending"}
          orderId={order.id}
          status={order.status}
          confirmed={Boolean(confirmedAt)}
          onChanged={() => {
            setNotice(null);
            onConfirmed();
          }}
        />
      ) : null}
      {error ? (
        <p className="text-sm text-danger" role="alert">
          {error}
        </p>
      ) : null}
      {notice ? <p className="text-sm text-success">{notice}</p> : null}
    </div>
  );
}
