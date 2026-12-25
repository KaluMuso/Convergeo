"use client";

import { useSearchParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useCallback, useState } from "react";

import { getApiBaseUrl } from "../../../../../../lib/api-base-url";
import { getVendorEventScannerUrl } from "../../../../(marketing)/sell/_components/vendor-app";

export function EventTeamAcceptForm() {
  const t = useTranslations("events.teamAccept");
  const locale = useLocale();
  const searchParams = useSearchParams();
  const initialToken = searchParams.get("token") ?? "";
  const [token, setToken] = useState(initialToken);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [joinedEventId, setJoinedEventId] = useState<string | null>(null);

  const onSubmit = useCallback(async () => {
    setError(null);
    setBusy(true);
    try {
      const { createBrowserClient } = await import("@vergeo/auth");
      const supabase = createBrowserClient();
      const { data } = await supabase.auth.getSession();
      const access = data.session?.access_token;
      if (!access) {
        setError(t("loginRequired"));
        return;
      }
      const response = await fetch(
        `${getApiBaseUrl().replace(/\/$/, "")}/account/event-team/accept`,
        {
          method: "POST",
          headers: {
            Authorization: `Bearer ${access}`,
            "Content-Type": "application/json",
            Accept: "application/json",
          },
          body: JSON.stringify({ token: token.trim() }),
        },
      );
      if (!response.ok) {
        setError(t("failed"));
        return;
      }
      const joined = (await response.json()) as { event_id: string };
      setJoinedEventId(joined.event_id);
    } catch {
      setError(t("failed"));
    } finally {
      setBusy(false);
    }
  }, [t, token]);

  if (joinedEventId) {
    return (
      <div className="flex max-w-md flex-col gap-3">
        <p className="text-sm text-success" role="status">
          {t("success")}
        </p>
        <a
          href={getVendorEventScannerUrl(locale, joinedEventId)}
          className="inline-flex min-h-11 w-full items-center justify-center rounded bg-primary px-4 text-sm font-semibold text-[var(--primary-btn-fg)] focus-visible:outline-none focus-visible:shadow-focusRing sm:w-auto"
        >
          {t("openScanner")}
        </a>
        <p className="text-sm text-text-2">{t("scannerHint")}</p>
      </div>
    );
  }

  return (
    <form
      className="flex max-w-md flex-col gap-3"
      onSubmit={(event) => {
        event.preventDefault();
        void onSubmit();
      }}
    >
      <label htmlFor="event-team-token" className="flex flex-col gap-1.5 text-sm">
        <span className="font-medium">{t("tokenLabel")}</span>
        <input
          id="event-team-token"
          name="token"
          className="min-h-11 w-full max-w-full rounded-md border border-border bg-bg px-3 focus-visible:outline-none focus-visible:shadow-focusRing"
          value={token}
          onChange={(event) => setToken(event.target.value)}
          autoComplete="off"
        />
      </label>
      <button
        type="submit"
        className="inline-flex min-h-11 w-full items-center justify-center rounded bg-primary px-4 text-sm font-semibold text-[var(--primary-btn-fg)] focus-visible:outline-none focus-visible:shadow-focusRing disabled:opacity-50 sm:w-auto"
        disabled={busy || !token.trim()}
      >
        {busy ? t("submitting") : t("cta")}
      </button>
      {error ? (
        <p className="text-sm text-danger" role="alert">
          {error}
        </p>
      ) : null}
    </form>
  );
}
