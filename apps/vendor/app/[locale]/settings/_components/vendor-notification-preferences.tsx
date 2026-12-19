"use client";

import { Switch } from "@vergeo/ui/src/switch";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import {
  createAccountPreferencesClient,
  resolveVendorWhatsappPreference,
  type VendorNotificationPrefs,
} from "../../../../lib/account-preferences-client";

import { VendorWhatsappOptIn } from "./vendor-whatsapp-opt-in";

type Props = {
  accessToken: string | null;
};

export function VendorNotificationPreferences({ accessToken }: Props) {
  const t = useTranslations("vendor");
  const [prefs, setPrefs] = useState<VendorNotificationPrefs>({
    whatsapp: true,
    sms: true,
    email: true,
  });
  const [loading, setLoading] = useState(true);
  const [savingChannel, setSavingChannel] = useState<"sms" | "email" | null>(null);
  const [failedChannel, setFailedChannel] = useState<"sms" | "email" | null>(null);

  const getToken = useCallback(() => accessToken, [accessToken]);

  useEffect(() => {
    if (!accessToken) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    createAccountPreferencesClient(getToken)
      .getPreferences()
      .then((response) => {
        if (!cancelled) {
          setPrefs({
            ...response.notif_prefs,
            whatsapp: resolveVendorWhatsappPreference(response),
          });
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

  const patchChannel = async (channel: "sms" | "email", next: boolean) => {
    if (!accessToken) return;
    setSavingChannel(channel);
    setFailedChannel(null);
    setPrefs((current) => ({ ...current, [channel]: next }));
    try {
      const updated = await createAccountPreferencesClient(getToken).patchPreferences({
        [channel]: next,
      });
      setPrefs({
        ...updated.notif_prefs,
        whatsapp: resolveVendorWhatsappPreference(updated),
      });
    } catch {
      setFailedChannel(channel);
      setPrefs((current) => ({ ...current, [channel]: !next }));
    } finally {
      setSavingChannel(null);
    }
  };

  if (loading) {
    return <p className="text-sm text-text-2">{t("settings.notifications.loading")}</p>;
  }

  return (
    <div className="space-y-4">
      <VendorWhatsappOptIn accessToken={accessToken} />
      <Switch
        id="vendor-pref-sms"
        label={
          <span>
            <span className="block font-medium">{t("settings.notifications.sms")}</span>
            <span className="block text-sm text-text-2">{t("settings.notifications.smsHelp")}</span>
          </span>
        }
        checked={prefs.sms}
        disabled={savingChannel === "sms" || !accessToken}
        data-testid="vendor-pref-sms"
        onChange={(event) => void patchChannel("sms", event.target.checked)}
      />
      {failedChannel === "sms" ? (
        <p role="alert" className="text-sm text-danger">
          {t("settings.notifications.channelSaveFailed")}
        </p>
      ) : null}
      <Switch
        id="vendor-pref-email"
        label={
          <span>
            <span className="block font-medium">{t("settings.notifications.email")}</span>
            <span className="block text-sm text-text-2">
              {t("settings.notifications.emailHelp")}
            </span>
          </span>
        }
        checked={prefs.email}
        disabled={savingChannel === "email" || !accessToken}
        data-testid="vendor-pref-email"
        onChange={(event) => void patchChannel("email", event.target.checked)}
      />
      {failedChannel === "email" ? (
        <p role="alert" className="text-sm text-danger">
          {t("settings.notifications.channelSaveFailed")}
        </p>
      ) : null}
    </div>
  );
}
