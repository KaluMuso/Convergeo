"use client";

import { WhatsappOptInField } from "@vergeo/ui/src/whatsapp-opt-in-field";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import {
  createAccountPreferencesClient,
  resolveVendorWhatsappPreference,
} from "../../../../lib/account-preferences-client";

type Props = {
  accessToken: string | null;
};

export function VendorWhatsappOptIn({ accessToken }: Props) {
  const t = useTranslations("vendor");
  const [checked, setChecked] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);

  const getToken = useCallback(() => accessToken, [accessToken]);

  useEffect(() => {
    if (!accessToken) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    const client = createAccountPreferencesClient(getToken);
    client
      .getPreferences()
      .then((prefs) => {
        if (!cancelled) {
          setChecked(resolveVendorWhatsappPreference(prefs));
          setLoading(false);
        }
      })
      .catch(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [accessToken, getToken]);

  const onChange = async (next: boolean) => {
    if (!accessToken) return;
    setSaving(true);
    setFailed(false);
    setChecked(next);
    try {
      const client = createAccountPreferencesClient(getToken);
      const updated = await client.patchPreferences({ whatsapp: next });
      setChecked(resolveVendorWhatsappPreference(updated));
    } catch {
      setFailed(true);
      setChecked((current) => !next);
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return <p className="text-sm text-text-2">{t("settings.notifications.whatsappSaving")}</p>;
  }

  return (
    <div className="space-y-2">
      <WhatsappOptInField
        id="vendor-settings-whatsapp-opt-in"
        label={t("settings.notifications.whatsappOptIn")}
        stopHint={t("settings.notifications.whatsappStopHint")}
        checked={checked}
        disabled={saving || !accessToken}
        onChange={(value) => void onChange(value)}
      />
      {failed ? (
        <p role="alert" className="text-sm text-danger">
          {t("settings.notifications.whatsappSaveFailed")}
        </p>
      ) : null}
    </div>
  );
}
