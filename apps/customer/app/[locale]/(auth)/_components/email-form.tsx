"use client";

import { getBrowserClient } from "@vergeo/auth/browser-client-lazy";
import { Button } from "@vergeo/ui/src/button";
import { FormField } from "@vergeo/ui/src/form-field";
import { Input } from "@vergeo/ui/src/input";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { visibleAuthFieldError } from "./auth-deferred-errors";
import { describeAuthFailure, type AuthFailureStage } from "./auth-diagnostics";
import { isPasswordLengthAllowed } from "./email-password-policy";
import { navigateAfterPortalAuth } from "./post-auth-navigation";

import type { ParsedAuthError } from "./auth-utils";
import type { AuthPortal } from "@vergeo/auth/portal";

type EmailFormLabels = {
  emailLabel: string;
  passwordLabel: string;
  /** Shown under the password box when creating an account. */
  passwordHelp?: string;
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
  signupConfirmation?: string;
  network?: string;
  unavailable?: string;
  forgotPassword?: string;
};

function messageForAuthError(
  parsed: ParsedAuthError,
  labels: EmailFormLabels,
  mode: "login" | "signup",
): string {
  if (parsed.code === "network") {
    return labels.network ?? labels.generic;
  }
  if (parsed.code === "client_unavailable" || parsed.code === "service_unavailable") {
    return labels.unavailable ?? labels.generic;
  }
  if (parsed.code === "throttled" && parsed.retryAfterSeconds) {
    return labels.throttled.replace("{seconds}", String(parsed.retryAfterSeconds));
  }
  if (parsed.code === "email_not_confirmed") {
    return labels.emailNotConfirmed;
  }
  if (parsed.code === "invalid_email") {
    return labels.invalidEmail;
  }
  if (mode === "signup" && parsed.code === "already_registered") {
    return labels.alreadyRegistered;
  }
  if (mode === "login" && (parsed.code === "invalid_credentials" || parsed.code === "wrong_code")) {
    return labels.invalidCredentials;
  }
  return labels.generic;
}

type EmailFormProps = {
  locale: string;
  labels: EmailFormLabels;
  mode: "login" | "signup";
  portal: AuthPortal;
  defaultNextPath: string;
  nextParam?: string | null;
};

export function EmailForm({
  locale,
  labels,
  mode,
  portal,
  defaultNextPath,
  nextParam,
}: EmailFormProps) {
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
    submitAttempted && password.trim() && !isPasswordLengthAllowed(password, mode)
      ? labels.invalidPassword
      : undefined;
  const emailError = emailFormatError ?? emailRequiredError;
  const passwordError = passwordFormatError ?? passwordRequiredError;

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFormError(null);
    setSubmitAttempted(true);

    if (emailMissing || passwordMissing) {
      return;
    }

    if (!isValidEmail(email)) {
      return;
    }

    if (!isPasswordLengthAllowed(password, mode)) {
      return;
    }

    setLoading(true);

    let stage: AuthFailureStage = "initialize";
    const showFailure = (error: unknown) => {
      const { parsed, diagnostic } = describeAuthFailure(error, stage, portal, mode);
      console.warn("auth_failure", diagnostic);
      setFormError(messageForAuthError(parsed, labels, mode));
    };

    try {
      const supabase = await getBrowserClient();
      stage = "authenticate";

      if (mode === "signup") {
        // The confirmation link must bring the person back to the site they signed up on.
        // Without this it opens the provider's default site, which for a shop signing up in
        // the vendor app is the shopping site.
        const { data, error } = await supabase.auth.signUp({
          email,
          password,
          options: { emailRedirectTo: `${window.location.origin}${defaultNextPath}` },
        });
        if (error) {
          showFailure(error);
          return;
        }
        if (!data.session) {
          setPassword("");
          setConfirmationPending(true);
          return;
        }
      } else {
        const { error } = await supabase.auth.signInWithPassword({ email, password });
        if (error) {
          showFailure(error);
          return;
        }
      }

      stage = "navigate";
      await navigateAfterPortalAuth({
        router,
        locale,
        portal,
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
      <p role="status" className="font-body text-sm text-text-2">
        {labels.signupConfirmation ?? labels.emailNotConfirmed}
      </p>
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
        helpText={mode === "signup" ? labels.passwordHelp : undefined}
        errorMessage={passwordError}
      >
        <Input
          size="lg"
          type="password"
          autoComplete={mode === "signup" ? "new-password" : "current-password"}
          value={password}
          error={Boolean(passwordError)}
          onChange={(event) => setPassword(event.target.value)}
          onBlur={() => setTouched((prev) => ({ ...prev, password: true }))}
        />
      </FormField>

      {mode === "login" && labels.forgotPassword ? (
        <div className="-mt-1 flex justify-end">
          <Link
            href={`/${locale}/reset-password`}
            className="min-h-11 inline-flex items-center font-body text-sm text-primary underline-offset-2 hover:underline"
          >
            {labels.forgotPassword}
          </Link>
        </div>
      ) : null}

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
