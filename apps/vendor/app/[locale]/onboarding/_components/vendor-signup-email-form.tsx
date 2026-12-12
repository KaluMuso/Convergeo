"use client";

import { getBrowserClient } from "@vergeo/auth/browser-client-lazy";
import { Button } from "@vergeo/ui/src/button";
import { FormField } from "@vergeo/ui/src/form-field";
import { Input } from "@vergeo/ui/src/input";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { visibleAuthFieldError } from "../../../../../customer/app/[locale]/(auth)/_components/auth-deferred-errors";
import { describeAuthFailure } from "../../../../../customer/app/[locale]/(auth)/_components/auth-diagnostics";
import { isPasswordLengthAllowed } from "../../../../../customer/app/[locale]/(auth)/_components/email-password-policy";
import { navigateAfterPortalAuth } from "../../../../../customer/app/[locale]/(auth)/_components/post-auth-navigation";

import { VendorSignupEmailConfirmation } from "./vendor-signup-email-confirmation";

import type { AuthFailureStage } from "../../../../../customer/app/[locale]/(auth)/_components/auth-diagnostics";
import type { ParsedAuthError } from "../../../../../customer/app/[locale]/(auth)/_components/auth-utils";

export type VendorSignupEmailFormLabels = {
  emailLabel: string;
  passwordLabel: string;
  submit: string;
  loading: string;
  required: string;
  invalidEmail: string;
  invalidPassword: string;
  generic: string;
  throttled: string;
  invalidCredentials: string;
  emailNotConfirmed: string;
  alreadyRegistered: string;
  confirmation: {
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
};

function messageForAuthError(parsed: ParsedAuthError, labels: VendorSignupEmailFormLabels): string {
  if (parsed.code === "throttled" && parsed.retryAfterSeconds) {
    return labels.throttled.replace("{seconds}", String(parsed.retryAfterSeconds));
  }
  if (parsed.code === "invalid_email") {
    return labels.invalidEmail;
  }
  if (parsed.code === "already_registered") {
    return labels.alreadyRegistered;
  }
  return labels.generic;
}

type VendorSignupEmailFormProps = {
  locale: string;
  labels: VendorSignupEmailFormLabels;
  defaultNextPath: string;
  nextParam?: string | null;
};

export function VendorSignupEmailForm({
  locale,
  labels,
  defaultNextPath,
  nextParam,
}: VendorSignupEmailFormProps) {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [submitAttempted, setSubmitAttempted] = useState(false);
  const [touched, setTouched] = useState({ email: false, password: false });
  const [confirmationPending, setConfirmationPending] = useState(false);
  const [loading, setLoading] = useState(false);

  const isValidEmail = (value: string): boolean => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value);

  const emailMissing = !email.trim();
  const passwordMissing = !password.trim();
  const emailRequiredError = visibleAuthFieldError({
    invalid: emailMissing,
    submitAttempted,
    touched: touched.email,
    message: labels.required,
  });
  const passwordRequiredError = visibleAuthFieldError({
    invalid: passwordMissing,
    submitAttempted,
    touched: touched.password,
    message: labels.required,
  });
  const emailFormatError =
    submitAttempted && email.trim() && !isValidEmail(email) ? labels.invalidEmail : undefined;
  const passwordFormatError =
    submitAttempted && password.trim() && !isPasswordLengthAllowed(password, "signup")
      ? labels.invalidPassword
      : undefined;
  const emailError = emailFormatError ?? emailRequiredError;
  const passwordError = passwordFormatError ?? passwordRequiredError;

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFormError(null);
    setSubmitAttempted(true);

    if (
      emailMissing ||
      passwordMissing ||
      !isValidEmail(email) ||
      !isPasswordLengthAllowed(password, "signup")
    ) {
      return;
    }

    setLoading(true);

    let stage: AuthFailureStage = "initialize";
    const showFailure = (error: unknown) => {
      const { parsed, diagnostic } = describeAuthFailure(error, stage, "vendor", "signup");
      console.warn("auth_failure", diagnostic);
      setFormError(messageForAuthError(parsed, labels));
    };

    try {
      const supabase = await getBrowserClient();
      stage = "authenticate";
      const { data, error } = await supabase.auth.signUp({ email, password });
      if (error) {
        showFailure(error);
        return;
      }
      if (!data.session) {
        setPassword("");
        setConfirmationPending(true);
        return;
      }

      stage = "navigate";
      await navigateAfterPortalAuth({
        router,
        locale,
        portal: "vendor",
        nextParam,
        fallbackPath: defaultNextPath,
      });
    } catch (error) {
      showFailure(error);
    } finally {
      setLoading(false);
    }
  };

  if (confirmationPending) {
    return (
      <VendorSignupEmailConfirmation
        email={email}
        labels={labels.confirmation}
        onWrongEmail={() => {
          setConfirmationPending(false);
          setFormError(null);
          setSubmitAttempted(false);
          setTouched({ email: false, password: false });
        }}
      />
    );
  }

  return (
    <form
      className="flex w-full flex-col gap-4"
      noValidate
      onSubmit={(event) => void handleSubmit(event)}
    >
      <FormField label={labels.emailLabel} required requiredMarker="*" errorMessage={emailError}>
        <Input
          size="lg"
          type="email"
          autoComplete="email"
          value={email}
          error={Boolean(emailError)}
          onChange={(event) => setEmail(event.target.value)}
          onBlur={() => setTouched((prev) => ({ ...prev, email: true }))}
        />
      </FormField>

      <FormField
        label={labels.passwordLabel}
        required
        requiredMarker="*"
        errorMessage={passwordError}
      >
        <Input
          size="lg"
          type="password"
          autoComplete="new-password"
          value={password}
          error={Boolean(passwordError)}
          onChange={(event) => setPassword(event.target.value)}
          onBlur={() => setTouched((prev) => ({ ...prev, password: true }))}
        />
      </FormField>

      {formError ? (
        <p role="alert" className="font-body text-sm text-danger">
          {formError}
        </p>
      ) : null}

      <Button
        type="submit"
        size="lg"
        className="w-full"
        loading={loading}
        loadingLabel={labels.loading}
      >
        {labels.submit}
      </Button>
    </form>
  );
}
