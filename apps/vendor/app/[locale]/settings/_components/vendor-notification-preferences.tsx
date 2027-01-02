"use client";

import { Switch } from "@vergeo/ui/src/switch";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { createAccountPreferencesClient } from "../../../../lib/account-preferences-client";

import { VendorWhatsappOptIn } from "./vendor-whatsapp-opt-in";

type Props = {
  accessToken: string | null;
};

/** WhatsApp first, then email. SMS is parked (see notifications/fallback.py). */
export function VendorNotificationPreferences({ accessToken }: Props) {
  const t = useTranslations("vendor");
  // null until the saved value arrives, so the switch never shows a guess.
  const [email, setEmail] = useState<boolean | null>(null);
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);

  const getToken = useCallback(() => accessToken, [accessToken]);

  useEffect(() => {
    if (!accessToken) return;
    let cancelled = false;
    setLoadFailed(false);
    createAccountPreferencesClient(getToken)
      .getPreferences()
      .then((response) => {
        if (!cancelled) setEmail(response.notif_prefs.email);
      })
      .catch(() => {
        if (!cancelled) setLoadFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, [accessToken, getToken]);

  const onEmailChange = async (next: boolean) => {
    setSaving(true);
    setFailed(false);
    setEmail(next);
    try {
      const updated = await createAccountPreferencesClient(getToken).patchPreferences({
        email: next,
      });
      setEmail(updated.notif_prefs.email);
    } catch {
      setFailed(true);
      setEmail(!next);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-4">
      <VendorWhatsappOptIn accessToken={accessToken} />
      {loadFailed ? (
        <p role="alert" className="text-sm text-danger">
          {t("settings.notifications.emailLoadFailed")}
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
        checked={email ?? false}
        disabled={email === null || saving}
        data-testid="vendor-pref-email"
        onChange={(event) => void onEmailChange(event.target.checked)}
      />
      {failed ? (
        <p role="alert" className="text-sm text-danger">
          {t("settings.notifications.channelSaveFailed")}
        </p>
      ) : null}
    </div>
  );
}
