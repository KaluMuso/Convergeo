"use client";

import { useSession } from "@vergeo/auth/use-session";
import { ApiError } from "@vergeo/config";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { createTaxIdsClient, type TaxIdsClient } from "../../_lib/tax-ids/client";
import { taxIdsErrorKey } from "../../_lib/tax-ids/errors";
import { tpinPayload, validateTpinInput } from "../../_lib/tax-ids/validation";
import { Button, FormField, Input } from "../../listings/new/_lib/ui";

type Props = {
  client?: TaxIdsClient;
  enabled?: boolean;
};

export function TpinFieldCard({ client: injected, enabled = true }: Props) {
  const t = useTranslations("vendor");
  const { session } = useSession();
  const token = session?.access_token ?? null;
  const getToken = useCallback(() => token, [token]);
  const client = useMemo(() => injected ?? createTaxIdsClient(getToken), [injected, getToken]);

  const [tpin, setTpin] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [unavailable, setUnavailable] = useState(false);
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [bannerError, setBannerError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);
  const [saving, setSaving] = useState(false);

  const hasToken = token !== null;

  useEffect(() => {
    if (!enabled || !hasToken) {
      return;
    }
    let cancelled = false;
    client
      .getTpin()
      .then((row) => {
        if (cancelled) return;
        setTpin(row.tpin ?? "");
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
  }, [client, enabled, hasToken, t]);

  if (!enabled || !hasToken) {
    return null;
  }

  const onSave = async () => {
    setFieldError(null);
    setBannerError(unavailable ? t("taxIds.errors.unavailable") : null);
    setSuccess(false);
    const verdict = validateTpinInput(tpin);
    if (verdict === "invalid") {
      setFieldError(t("taxIds.errors.tpinInvalid"));
      return;
    }
    if (unavailable) {
      return;
    }
    setSaving(true);
    try {
      const updated = await client.putTpin(tpinPayload(tpin));
      setTpin(updated.tpin ?? "");
      setSuccess(true);
    } catch (error) {
      if (error instanceof ApiError && error.status === 503) {
        setUnavailable(true);
        setBannerError(t("taxIds.errors.unavailable"));
      } else {
        setBannerError(t(taxIdsErrorKey(error, "taxIds.errors.saveFailed")));
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <section
      className="space-y-3 rounded-xl border border-border bg-surface p-4 shadow-1"
      data-testid="vendor-tpin-section"
      aria-labelledby="vendor-tpin-heading"
    >
      <div className="space-y-1">
        <h2 id="vendor-tpin-heading" className="text-sm font-semibold text-text">
          {t("taxIds.tpin.sectionTitle")}
        </h2>
        <p className="text-sm text-text-2">{t("taxIds.tpin.intro")}</p>
      </div>

      {bannerError ? (
        <p className="text-sm text-text-2" role="status" data-testid="vendor-tpin-unavailable">
          {bannerError}
        </p>
      ) : null}

      <FormField
        id="vendor-zra-tpin"
        label={t("taxIds.tpin.label")}
        helpText={t("taxIds.tpin.help")}
        errorMessage={fieldError ?? undefined}
      >
        <Input
          inputMode="numeric"
          autoComplete="off"
          value={tpin}
          onChange={(event) => {
            setTpin(event.target.value);
            setLoaded(true);
            setFieldError(null);
            setSuccess(false);
          }}
          placeholder={t("taxIds.tpin.placeholder")}
          disabled={saving}
          className="min-h-11 w-full"
          data-testid="vendor-tpin-input"
        />
      </FormField>

      {success ? (
        <p className="text-sm text-success" role="status">
          {t("taxIds.tpin.saved")}
        </p>
      ) : null}

      <Button
        type="button"
        className="min-h-11 w-full"
        loading={saving}
        loadingLabel={t("taxIds.tpin.saving")}
        disabled={!loaded || saving}
        onClick={() => void onSave()}
        data-testid="vendor-tpin-save"
      >
        {t("taxIds.tpin.save")}
      </Button>
    </section>
  );
}
