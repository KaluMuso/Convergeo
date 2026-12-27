"use client";

import {
  getAnalyticsConsent,
  isGlobalPrivacyControlOn,
  setAnalyticsConsent,
} from "@vergeo/analytics/consent";
import { getBrowserClient } from "@vergeo/auth/browser-client-lazy";
import { createApiClient } from "@vergeo/config";
import { Button } from "@vergeo/ui/src/button";
import { Switch } from "@vergeo/ui/src/switch";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";

import { getApiBaseUrl } from "../../../../lib/api-base-url";
import { clearUserCaches } from "../../../../lib/clear-user-caches";
import {
  type DeliveryConsent,
  isConsentCurrent,
  loadDeliveryConsent,
  saveDeliveryConsent,
} from "../../../../lib/delivery-consent";

const API_BASE_URL = getApiBaseUrl();
const DELETE_CONFIRMATION_PHRASE = "DELETE MY ACCOUNT";

type ExportResponse = {
  export_id: string;
  download_url: string;
  expires_in_seconds: number;
};

export default function AccountPrivacyPage() {
  const params = useParams<{ locale: string }>();
  const locale = params.locale;

  useEffect(() => {
    const existing = document.querySelector('meta[name="robots"]');
    if (existing) {
      existing.setAttribute("content", "noindex, nofollow");
      return;
    }
    const meta = document.createElement("meta");
    meta.name = "robots";
    meta.content = "noindex, nofollow";
    document.head.appendChild(meta);
  }, []);

  return (
    <div className="flex w-full max-w-2xl flex-col gap-8">
      <PrivacyIntro locale={locale} />
      <DeliveryConsentSection locale={locale} />
      <AnalyticsSection />
      <ExportSection locale={locale} />
      <DeleteSection locale={locale} />
    </div>
  );
}

function PrivacyIntro({ locale }: { locale: string }) {
  const t = useTranslations("account.privacy");

  return (
    <>
      <header className="space-y-2">
        <p className="text-sm text-muted">
          <Link
            className="inline-flex min-h-11 items-center underline underline-offset-2"
            href={`/${locale}/account`}
          >
            {t("backToAccount")}
          </Link>
        </p>
        <h2 className="font-display text-2xl font-semibold tracking-tight">{t("title")}</h2>
        <p className="text-sm leading-relaxed text-muted">{t("description")}</p>
      </header>
      <p className="rounded-lg border border-border bg-bg-2/60 px-4 py-3 text-sm leading-relaxed text-muted">
        {t("retentionNote")}
      </p>
    </>
  );
}

function DeliveryConsentSection({ locale }: { locale: string }) {
  const t = useTranslations("account.privacy.deliveryConsent");
  const [consent, setConsent] = useState<DeliveryConsent | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    loadDeliveryConsent().then(
      (value) => {
        if (active) {
          setConsent(value);
          setLoaded(true);
        }
      },
      () => {
        if (active) {
          setError(t("loadFailed"));
          setLoaded(true);
        }
      },
    );
    return () => {
      active = false;
    };
  }, [t]);

  const granted = isConsentCurrent(consent);

  const toggle = async (next: boolean) => {
    setSaving(true);
    setError(null);
    try {
      setConsent(await saveDeliveryConsent(next, "settings"));
    } catch {
      setError(t("saveFailed"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <section
      aria-labelledby="delivery-consent-heading"
      className="space-y-3 rounded-xl border border-border p-4"
    >
      <h2 id="delivery-consent-heading" className="text-lg font-semibold">
        {t("title")}
      </h2>
      <p className="text-sm leading-relaxed text-muted">{t("description")}</p>
      <label className="flex min-h-11 items-start gap-3 text-sm">
        <input
          type="checkbox"
          className="mt-1 h-5 w-5"
          checked={granted}
          disabled={!loaded || saving}
          onChange={(event) => void toggle(event.target.checked)}
          data-testid="delivery-consent-toggle"
        />
        <span>{t("label")}</span>
      </label>
      <p className="text-xs text-muted" role="status">
        {!loaded
          ? t("loading")
          : granted && consent?.recorded_at
            ? t("grantedAt", {
                at: new Date(consent.recorded_at).toLocaleDateString(`${locale}-ZM`),
              })
            : t("notGranted")}
      </p>
      {error ? <p className="text-sm text-danger">{error}</p> : null}
    </section>
  );
}

/**
 * Analytics opt-out (1A-09). Off keeps anonymous counts only: no visitor id, no journeys,
 * no sign-in link. Only an explicit "denied" turns it off; absent a choice it is on. Global
 * Privacy Control forces it off and locks the switch (the browser setting is respected).
 */
function AnalyticsSection() {
  const t = useTranslations("account.privacy.analytics");
  const [enabled, setEnabled] = useState(true);
  const [gpc, setGpc] = useState(false);

  useEffect(() => {
    const gpcOn = isGlobalPrivacyControlOn();
    setGpc(gpcOn);
    setEnabled(!gpcOn && getAnalyticsConsent() !== "denied");
  }, []);

  const handleChange = (next: boolean) => {
    setAnalyticsConsent(next ? "granted" : "denied");
    setEnabled(next);
  };

  return (
    <section
      aria-labelledby="analytics-heading"
      className="space-y-3 rounded-xl border border-border p-4"
    >
      <h2 id="analytics-heading" className="text-lg font-semibold">
        {t("title")}
      </h2>
      <p className="text-sm leading-relaxed text-muted">{t("description")}</p>
      <Switch
        checked={enabled}
        disabled={gpc}
        label={t("toggleLabel")}
        onChange={(event) => handleChange(event.target.checked)}
      />
      <p aria-live="polite" className="text-sm leading-relaxed text-muted">
        {gpc ? t("gpc") : enabled ? t("on") : t("off")}
      </p>
    </section>
  );
}

function ExportSection({ locale }: { locale: string }) {
  const t = useTranslations("account.privacy.export");
  const [loading, setLoading] = useState(false);
  const [downloadUrl, setDownloadUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const api = useMemo(
    () =>
      createApiClient({
        baseUrl: API_BASE_URL,
        getToken: async () => {
          const supabase = await getBrowserClient();
          const { data } = await supabase.auth.getSession();
          return data.session?.access_token ?? null;
        },
      }),
    [],
  );

  const handleExport = async () => {
    setLoading(true);
    setError(null);
    setDownloadUrl(null);
    try {
      const result = await api.request<ExportResponse>("/account/export", {
        method: "POST",
      });
      setDownloadUrl(result.download_url);
    } catch {
      setError(t("error"));
    } finally {
      setLoading(false);
    }
  };

  return (
    <section
      aria-labelledby="export-heading"
      className="space-y-3 rounded-xl border border-border p-4"
    >
      <h2 id="export-heading" className="text-lg font-semibold">
        {t("title")}
      </h2>
      <p className="text-sm leading-relaxed text-muted">{t("description")}</p>
      <Button
        className="min-h-11 w-full"
        loading={loading}
        loadingLabel={t("loading")}
        onClick={handleExport}
        type="button"
      >
        {t("button")}
      </Button>
      {downloadUrl ? (
        <p className="text-sm text-primary">
          <a
            className="font-medium underline underline-offset-2"
            href={downloadUrl}
            rel="noreferrer"
          >
            {t("success")}
          </a>
        </p>
      ) : null}
      {error ? <p className="text-sm text-danger">{error}</p> : null}
      <p className="text-xs text-muted">
        <Link
          className="inline-flex min-h-11 items-center underline underline-offset-2"
          href={`/${locale}/legal/privacy`}
        >
          {t("policyLink")}
        </Link>
      </p>
    </section>
  );
}

function DeleteSection({ locale }: { locale: string }) {
  const t = useTranslations("account.privacy.delete");
  const [phrase, setPhrase] = useState("");
  const [otp, setOtp] = useState("");
  const [email, setEmail] = useState<string | null>(null);
  const [otpSent, setOtpSent] = useState(false);
  const [loading, setLoading] = useState(false);
  const [otpLoading, setOtpLoading] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const api = useMemo(
    () =>
      createApiClient({
        baseUrl: API_BASE_URL,
        getToken: async () => {
          const supabase = await getBrowserClient();
          const { data } = await supabase.auth.getSession();
          return data.session?.access_token ?? null;
        },
      }),
    [],
  );

  useEffect(() => {
    const loadEmail = async () => {
      const supabase = await getBrowserClient();
      const { data } = await supabase.auth.getUser();
      const userEmail = data.user?.email;
      setEmail(typeof userEmail === "string" ? userEmail : null);
    };
    void loadEmail();
  }, []);

  const handleSendOtp = async () => {
    if (!email) {
      setError(t("emailRequired"));
      return;
    }
    setOtpLoading(true);
    setError(null);
    try {
      const supabase = await getBrowserClient();
      const { error: otpError } = await supabase.auth.signInWithOtp({
        email,
        options: { shouldCreateUser: false },
      });
      if (otpError) {
        setError(t("otpSendFailed"));
        return;
      }
      setOtpSent(true);
    } catch {
      setError(t("otpSendFailed"));
    } finally {
      setOtpLoading(false);
    }
  };

  const handleDelete = async () => {
    if (phrase.trim() !== DELETE_CONFIRMATION_PHRASE || otp.length < 6 || otp.length > 8) {
      return;
    }
    setLoading(true);
    setError(null);
    try {
      await api.request("/account/delete", {
        method: "POST",
        body: JSON.stringify({
          confirmation_phrase: phrase.trim(),
          otp,
          channel: "email",
        }),
      });
      setDone(true);
      const supabase = await getBrowserClient();
      await supabase.auth.signOut();
      await clearUserCaches();
    } catch {
      setError(t("error"));
    } finally {
      setLoading(false);
    }
  };

  const phraseMatches = phrase.trim() === DELETE_CONFIRMATION_PHRASE;
  const canSubmit = phraseMatches && otp.length >= 6 && otp.length <= 8 && !loading && !done;

  return (
    <section
      aria-labelledby="delete-heading"
      className="space-y-4 rounded-xl border border-danger/40 p-4"
    >
      <h2 id="delete-heading" className="text-lg font-semibold text-danger">
        {t("title")}
      </h2>
      <p className="text-sm leading-relaxed text-muted">{t("description")}</p>
      <p className="rounded-lg bg-danger/10 px-3 py-2 text-sm leading-relaxed text-danger">
        {t("warning")}
      </p>

      <div className="space-y-2">
        <label className="text-sm font-medium" htmlFor="delete-phrase">
          {t("confirmPhraseLabel")}
        </label>
        <input
          autoComplete="off"
          className="min-h-11 w-full rounded-md border border-border bg-surface px-3 text-sm"
          id="delete-phrase"
          onChange={(event) => setPhrase(event.target.value)}
          placeholder={t("confirmPhraseHint")}
          type="text"
          value={phrase}
        />
      </div>

      <div className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <span className="text-sm font-medium">{t("otpLabel")}</span>
          <Button
            className="min-h-11"
            disabled={otpLoading || !email || done}
            loading={otpLoading}
            loadingLabel={t("otpSending")}
            onClick={handleSendOtp}
            type="button"
            variant="secondary"
          >
            {otpSent ? t("otpResend") : t("sendOtp")}
          </Button>
        </div>
        {/* Email OTPs are 6-8 digits (prod Supabase sends 8), so no fixed-box field here. */}
        <input
          aria-label={t("otpAria")}
          autoComplete="one-time-code"
          className="min-h-11 w-full rounded-md border border-border bg-surface px-3 text-sm tracking-widest"
          id="delete-otp"
          inputMode="numeric"
          maxLength={8}
          onChange={(event) => setOtp(event.target.value.replace(/\D/g, "").slice(0, 8))}
          pattern="[0-9]{6,8}"
          type="text"
          value={otp}
        />
      </div>

      <Button
        className="min-h-11 w-full"
        disabled={!canSubmit}
        loading={loading}
        loadingLabel={t("loading")}
        onClick={handleDelete}
        type="button"
        variant="destructive"
      >
        {done ? t("success") : t("submit")}
      </Button>

      {done ? (
        <p className="text-sm text-muted">
          <Link className="underline underline-offset-2" href={`/${locale}/login`}>
            {t("returnToLogin")}
          </Link>
        </p>
      ) : null}
      {error ? <p className="text-sm text-danger">{error}</p> : null}
    </section>
  );
}
