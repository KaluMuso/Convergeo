"use client";

import { getBrowserClient } from "@vergeo/auth/browser-client-lazy";
import { useSession } from "@vergeo/auth/use-session";
import { ApiError, apiErrorMessages, apiErrorSentence } from "@vergeo/config";
import { detectZambiaNetwork } from "@vergeo/config/zambia-network";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { VENDOR_TEXT_LINK_CLASS } from "../../../../lib/vendor-text-link";
import { Button, FormField, Input, Select, Spinner } from "../../listings/new/_lib/ui";
import { payoutHoldNoticeBody } from "../_lib/payout-hold-notice";
import { createPayoutsClient, type PayoutBalances } from "../_lib/payouts-client";

type PayoutRail = "mtn" | "airtel" | "zamtel";

type PayoutMethodFormProps = {
  locale: string;
  /** From `feature_flags.payout_zamtel_enabled` (missing row = false). */
  payoutZamtelEnabled: boolean;
};

const RESEND_COOLDOWN_SECONDS = 60;

export function PayoutMethodForm({ locale, payoutZamtelEnabled }: PayoutMethodFormProps) {
  const t = useTranslations("vendor");
  const tCommon = useTranslations("common");
  const { session, loading: sessionLoading } = useSession();
  const [msisdn, setMsisdn] = useState("");
  const [rail, setRail] = useState<PayoutRail>("mtn");
  const [otp, setOtp] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [sendingCode, setSendingCode] = useState(false);
  const [resendCooldown, setResendCooldown] = useState(0);
  const [codeEmailed, setCodeEmailed] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [current, setCurrent] = useState<PayoutBalances | null>(null);

  const detectedNetwork = detectZambiaNetwork(msisdn);
  const zamtelBlocked = !payoutZamtelEnabled && detectedNetwork === "zamtel";
  const railMismatch =
    detectedNetwork !== null && detectedNetwork !== "zamtel" && detectedNetwork !== rail;
  const networkMismatch = zamtelBlocked || railMismatch;

  const savedZamtelReadOnly =
    !payoutZamtelEnabled && current?.payout_rail === "zamtel" && Boolean(current.payout_msisdn);

  const getToken = useCallback(() => session?.access_token ?? null, [session?.access_token]);
  const payoutsClient = useMemo(() => createPayoutsClient(getToken), [getToken]);

  const loadCurrent = useCallback(async () => {
    try {
      setCurrent(await payoutsClient.getBalances());
    } catch {
      setCurrent(null);
    }
  }, [payoutsClient]);

  useEffect(() => {
    if (session?.access_token) {
      void loadCurrent();
    }
  }, [session?.access_token, loadCurrent]);

  useEffect(() => {
    if (resendCooldown <= 0) {
      return;
    }
    const timer = window.setInterval(() => {
      setResendCooldown((current) => (current > 0 ? current - 1 : 0));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [resendCooldown]);

  const handleSendCode = async () => {
    const email = session?.user?.email;
    if (!email) {
      setError(t("payouts.errors.reauthRequired"));
      return;
    }
    setSendingCode(true);
    setError(null);
    try {
      const supabase = await getBrowserClient();
      const { error: otpError } = await supabase.auth.signInWithOtp({
        email,
        options: { shouldCreateUser: false },
      });
      if (otpError) {
        setCodeEmailed(false);
        setError(t("payouts.errors.otpSendFailed"));
        return;
      }
      setCodeEmailed(true);
      setResendCooldown(RESEND_COOLDOWN_SECONDS);
    } catch {
      setCodeEmailed(false);
      setError(t("payouts.errors.otpSendFailed"));
    } finally {
      setSendingCode(false);
    }
  };

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (networkMismatch || (!payoutZamtelEnabled && rail === "zamtel")) {
      setError(
        zamtelBlocked || rail === "zamtel"
          ? t("payouts.errors.zamtelUnavailable")
          : t("payouts.errors.networkMismatch"),
      );
      return;
    }
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      await payoutsClient.changeMethod({
        payout_msisdn: msisdn.trim(),
        payout_rail: rail,
        otp: otp.trim(),
        channel: "email",
      });
      setSuccess(t("payouts.method.success"));
      setOtp("");
      void loadCurrent();
    } catch (err) {
      if (err instanceof ApiError && err.code === "payout_method_name_mismatch") {
        setError(t("payouts.errors.nameMismatch"));
      } else if (err instanceof ApiError && err.code === "payout.number_in_use") {
        setError(t("payouts.errors.numberInUse"));
      } else if (err instanceof ApiError && err.code === "payout.rail_number_mismatch") {
        setError(t("payouts.errors.networkMismatch"));
      } else if (err instanceof ApiError && err.code === "reauth_required") {
        setError(t("payouts.errors.reauthRequired"));
      } else if (err instanceof ApiError && err.code === "reauth_failed") {
        setError(t("payouts.errors.otpFailed"));
      } else {
        setError(
          apiErrorSentence(
            err,
            apiErrorMessages((key) => tCommon(key as never)),
          ) ?? t("payouts.errors.methodFailed"),
        );
      }
    } finally {
      setSubmitting(false);
    }
  };

  if (sessionLoading) {
    return (
      <div className="flex min-h-[40vh] items-center justify-center">
        <Spinner label={t("payouts.loading")} />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-6">
      <header className="flex flex-col gap-1">
        <Link className={VENDOR_TEXT_LINK_CLASS} href={`/${locale}/payouts`}>
          {t("payouts.method.back")}
        </Link>
        <h1 className="font-display text-2xl font-semibold">{t("payouts.method.title")}</h1>
        <p className="text-sm text-text-2">{t("payouts.method.intro")}</p>
      </header>

      {savedZamtelReadOnly && current?.payout_msisdn ? (
        <div
          className="rounded-lg border border-border bg-surface-2 p-4 text-sm"
          data-testid="payout-saved-zamtel-readonly"
        >
          <p className="font-medium text-text">
            {t("payouts.method.savedZamtelReadOnly", {
              last4: current.payout_msisdn.slice(-4),
            })}
          </p>
          <p className="mt-1 text-text-2">{t("payouts.method.savedZamtelNote")}</p>
        </div>
      ) : current?.payout_msisdn ? (
        <p className="text-sm text-text-2" data-testid="payout-saved-number">
          {t("payouts.savedNumber", { last4: current.payout_msisdn.slice(-4) })}
        </p>
      ) : null}

      {current?.payouts_blocked ? (
        <div
          className="rounded-lg border border-warning/30 bg-warning/10 p-4 text-sm text-text"
          role="status"
          data-testid="payout-hold-notice"
        >
          <p className="font-medium">{t("payouts.hold.noticeTitle")}</p>
          <p className="mt-1" data-testid="payout-hold-notice-body">
            {payoutHoldNoticeBody(t, current.payout_hold_until, locale)}
          </p>
        </div>
      ) : null}

      {error ? (
        <p className="rounded-lg border border-danger/30 bg-danger/5 p-3 text-sm text-danger">
          {error}
        </p>
      ) : null}
      {success ? (
        <p className="rounded-lg border border-success/30 bg-success/5 p-3 text-sm text-success">
          {success}
        </p>
      ) : null}

      <form className="flex flex-col gap-4" onSubmit={(event) => void handleSubmit(event)}>
        <FormField label={t("payouts.method.msisdnLabel")} id="payout-msisdn">
          <Input
            inputMode="tel"
            placeholder={t("payouts.method.msisdnPlaceholder")}
            value={msisdn}
            onChange={(event) => {
              const next = event.target.value;
              setMsisdn(next);
              const network = detectZambiaNetwork(next);
              if (network && (network !== "zamtel" || payoutZamtelEnabled)) {
                setRail(network);
              }
            }}
            required
          />
        </FormField>

        <FormField label={t("payouts.method.railLabel")} id="payout-rail">
          <Select
            value={rail}
            onChange={(event) => setRail(event.target.value as PayoutRail)}
            data-testid="payout-rail-select"
          >
            <option value="mtn">{t("payouts.method.rails.mtn")}</option>
            <option value="airtel">{t("payouts.method.rails.airtel")}</option>
            {payoutZamtelEnabled ? (
              <option value="zamtel">{t("payouts.method.rails.zamtel")}</option>
            ) : null}
          </Select>
        </FormField>

        {networkMismatch ? (
          <p role="alert" className="text-sm text-danger" data-testid="payout-network-mismatch">
            {zamtelBlocked
              ? t("payouts.errors.zamtelUnavailable")
              : t("payouts.errors.networkMismatch")}
          </p>
        ) : null}

        <FormField label={t("payouts.method.otpLabel")} id="payout-otp">
          <Input
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={8}
            minLength={6}
            pattern="[0-9]{6,8}"
            placeholder={t("payouts.method.otpPlaceholder")}
            value={otp}
            onChange={(event) => setOtp(event.target.value.replace(/\D/g, ""))}
            required
          />
        </FormField>
        {codeEmailed ? (
          <p className="text-xs text-text-3" data-testid="payout-otp-emailed-help">
            {t("payouts.method.otpHelp")}
          </p>
        ) : null}
        <Button
          type="button"
          variant="secondary"
          disabled={sendingCode || resendCooldown > 0 || !session}
          loading={sendingCode}
          loadingLabel={t("payouts.method.sendingCode")}
          onClick={() => void handleSendCode()}
        >
          {resendCooldown > 0
            ? t("payouts.method.resendIn", { seconds: resendCooldown })
            : t("payouts.method.sendCode")}
        </Button>

        <Button
          disabled={submitting || !session || networkMismatch}
          loading={submitting}
          loadingLabel={t("payouts.method.saving")}
          type="submit"
        >
          {t("payouts.method.submit")}
        </Button>
      </form>
    </div>
  );
}
