"use client";

import { getBrowserClient } from "@vergeo/auth/browser-client-lazy";
import { Button } from "@vergeo/ui/src/button";
import { useState } from "react";

import { describeAuthFailure } from "../../../../../customer/app/[locale]/(auth)/_components/auth-diagnostics";
import { ResendCountdown } from "../../../../../customer/app/[locale]/(auth)/_components/resend-countdown";

type VendorSignupEmailConfirmationLabels = {
  title: string;
  body: string;
  sentTo: string;
  resend: string;
  resendIn: string;
  resendLoading: string;
  wrongEmail: string;
  resendFailed: string;
  throttled: string;
  generic: string;
};

type VendorSignupEmailConfirmationProps = {
  email: string;
  labels: VendorSignupEmailConfirmationLabels;
  onWrongEmail: () => void;
};

const RESEND_COOLDOWN_SECONDS = 60;

function resendFailureMessage(error: unknown, labels: VendorSignupEmailConfirmationLabels): string {
  const { parsed } = describeAuthFailure(error, "authenticate", "vendor", "signup");
  if (parsed.code === "throttled" && parsed.retryAfterSeconds) {
    return labels.throttled.replace("{seconds}", String(parsed.retryAfterSeconds));
  }
  return labels.resendFailed;
}

export function VendorSignupEmailConfirmation({
  email,
  labels,
  onWrongEmail,
}: VendorSignupEmailConfirmationProps) {
  const [actionError, setActionError] = useState<string | null>(null);

  const handleResend = async () => {
    setActionError(null);
    try {
      const supabase = await getBrowserClient();
      const { error } = await supabase.auth.resend({
        type: "signup",
        email,
      });
      if (error) {
        throw error;
      }
    } catch (caught) {
      setActionError(resendFailureMessage(caught, labels));
      throw caught;
    }
  };

  return (
    <div className="flex w-full flex-col gap-4" role="status">
      <div className="space-y-2 text-center">
        <h2 className="font-display text-h3 text-display-ink">{labels.title}</h2>
        <p className="font-body text-sm text-text-2">{labels.body}</p>
        <p className="font-body text-sm text-text">
          {labels.sentTo} <span className="font-medium">{email}</span>
        </p>
      </div>

      <ResendCountdown
        cooldownSeconds={RESEND_COOLDOWN_SECONDS}
        onResend={handleResend}
        resendLabel={labels.resend}
        resendInLabel={labels.resendIn}
        loadingLabel={labels.resendLoading}
      />

      <Button
        type="button"
        variant="ghost"
        size="md"
        className="w-full"
        loading={false}
        loadingLabel=""
        onClick={onWrongEmail}
      >
        {labels.wrongEmail}
      </Button>

      {actionError ? (
        <p role="alert" className="text-center font-body text-sm text-danger">
          {actionError}
        </p>
      ) : null}
    </div>
  );
}
