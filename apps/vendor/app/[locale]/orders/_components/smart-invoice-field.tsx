"use client";

import { useSession } from "@vergeo/auth/use-session";
import { ApiError } from "@vergeo/config";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { createTaxIdsClient, type TaxIdsClient } from "../../_lib/tax-ids/client";
import { taxIdsErrorKey } from "../../_lib/tax-ids/errors";
import {
  orderAllowsSmartInvoice,
  smartInvoicePayload,
  validateSmartInvoiceInput,
} from "../../_lib/tax-ids/validation";
import { Button, FormField, Input } from "../../listings/new/_lib/ui";

import type { OrderDetail } from "./action-bar";

type Props = {
  order: OrderDetail;
  client?: TaxIdsClient;
};

export function SmartInvoiceField({ order, client: injected }: Props) {
  const t = useTranslations("vendor");
  const { session } = useSession();
  const token = session?.access_token ?? null;
  const getToken = useCallback(() => token, [token]);
  const client = useMemo(() => injected ?? createTaxIdsClient(getToken), [injected, getToken]);

  const [value, setValue] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [unavailable, setUnavailable] = useState(false);
  const [bannerError, setBannerError] = useState<string | null>(null);
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);
  const [saving, setSaving] = useState(false);

  const editable = orderAllowsSmartInvoice(order);

  useEffect(() => {
    if (!token) {
      return;
    }
    let cancelled = false;
    client
      .getSmartInvoiceNo(order.id)
      .then((row) => {
        if (cancelled) return;
        setValue(row.seller_smart_invoice_no ?? "");
        setUnavailable(false);
        setBannerError(null);
        setLoaded(true);
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        // Any other load failure keeps Save disabled: saving the blank field would clear the
        // stored number. Typing in the field enables it again.
        if (error instanceof ApiError && error.status === 503) {
          setLoaded(true);
          setUnavailable(true);
          setBannerError(t("taxIds.errors.unavailable"));
          return;
        }
        setBannerError(t(taxIdsErrorKey(error, "taxIds.errors.loadFailed")));
      });
    return () => {
      cancelled = true;
    };
  }, [client, order.id, t, token]);

  const onSave = async () => {
    setFieldError(null);
    setBannerError(unavailable ? t("taxIds.errors.unavailable") : null);
    setSuccess(false);
    if (!editable) {
      setFieldError(t("taxIds.errors.orderNotPaid"));
      return;
    }
    const verdict = validateSmartInvoiceInput(value);
    if (verdict === "invalid") {
      setFieldError(t("taxIds.errors.smartInvoiceInvalid"));
      return;
    }
    if (unavailable) {
      return;
    }
    setSaving(true);
    try {
      const updated = await client.putSmartInvoiceNo(order.id, smartInvoicePayload(value));
      setValue(updated.seller_smart_invoice_no ?? "");
      setSuccess(true);
    } catch (error) {
      if (error instanceof ApiError && error.status === 503) {
        setUnavailable(true);
        setBannerError(t("taxIds.errors.unavailable"));
      } else {
        const key = taxIdsErrorKey(error, "taxIds.errors.saveFailed");
        if (key === "taxIds.errors.orderNotPaid") {
          setFieldError(t("taxIds.errors.orderNotPaid"));
        } else {
          setBannerError(t(key));
        }
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <section
      className="flex flex-col gap-3 rounded-lg border border-border bg-surface p-3"
      data-testid="vendor-smart-invoice-section"
      aria-labelledby="vendor-smart-invoice-heading"
    >
      <div className="space-y-1">
        <h2 id="vendor-smart-invoice-heading" className="text-sm font-semibold text-text">
          {t("taxIds.smartInvoice.heading")}
        </h2>
        <p className="text-sm text-text-2">{t("taxIds.smartInvoice.intro")}</p>
      </div>

      {bannerError ? (
        <p
          className="text-sm text-text-2"
          role="status"
          data-testid="vendor-smart-invoice-unavailable"
        >
          {bannerError}
        </p>
      ) : null}

      {!editable ? (
        <p className="text-sm text-text-2" data-testid="vendor-smart-invoice-not-yet">
          {t("taxIds.smartInvoice.whenPaid")}
        </p>
      ) : null}

      <FormField
        id="vendor-smart-invoice-no"
        label={t("taxIds.smartInvoice.label")}
        helpText={t("taxIds.smartInvoice.help")}
        errorMessage={fieldError ?? undefined}
      >
        <Input
          value={value}
          onChange={(event) => {
            setValue(event.target.value);
            setLoaded(true);
            setFieldError(null);
            setSuccess(false);
          }}
          maxLength={64}
          disabled={saving}
          className="min-h-11 w-full"
          data-testid="vendor-smart-invoice-input"
        />
      </FormField>

      {success ? (
        <p className="text-sm text-success" role="status">
          {t("taxIds.smartInvoice.saved")}
        </p>
      ) : null}

      <Button
        type="button"
        variant="secondary"
        className="min-h-11 w-full"
        loading={saving}
        loadingLabel={t("taxIds.smartInvoice.saving")}
        disabled={!loaded || saving || unavailable || !editable}
        onClick={() => void onSave()}
        data-testid="vendor-smart-invoice-save"
      >
        {t("taxIds.smartInvoice.save")}
      </Button>
    </section>
  );
}
