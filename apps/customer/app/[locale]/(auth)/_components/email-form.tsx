"use client";

import { getBrowserClient } from "@vergeo/auth/browser-client-lazy";
import { Button } from "@vergeo/ui/src/button";
import { FormField } from "@vergeo/ui/src/form-field";
import { Input } from "@vergeo/ui/src/input";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { describeAuthFailure, type AuthFailureStage } from "./auth-diagnostics";
import { isPasswordLengthAllowed } from "./email-password-policy";
import { navigateAfterPortalAuth } from "./post-auth-navigation";

import type { ParsedAuthError } from "./auth-utils";
import type { AuthPortal } from "@vergeo/auth/portal";

type EmailFormLabels = {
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
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [confirmationPending, setConfirmationPending] = useState(false);
  const [loading, setLoading] = useState(false);

  const isValidEmail = (value: string): boolean => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setErrorMessage(null);

    if (!email.trim() || !password.trim()) {
      setErrorMessage(labels.required);
      return;
    }

    if (!isValidEmail(email)) {
      setErrorMessage(labels.invalidEmail);
      return;
    }

    if (!isPasswordLengthAllowed(password, mode)) {
      setErrorMessage(labels.invalidPassword);
      return;
    }

    setLoading(true);

    let stage: AuthFailureStage = "initialize";
    const showFailure = (error: unknown) => {
      const { parsed, diagnostic } = describeAuthFailure(error, stage, portal, mode);
      console.warn("auth_failure", diagnostic);
      setErrorMessage(messageForAuthError(parsed, labels, mode));
    };

    try {
      const supabase = await getBrowserClient();
      stage = "authenticate";

      if (mode === "signup") {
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
    <form className="flex w-full flex-col gap-4" onSubmit={(event) => void handleSubmit(event)}>
      <FormField label={labels.emailLabel} required requiredMarker="*">
        <Input
          size="lg"
          type="email"
          autoComplete="email"
          value={email}
          error={Boolean(errorMessage)}
          onChange={(event) => setEmail(event.target.value)}
        />
      </FormField>

      <FormField label={labels.passwordLabel} required requiredMarker="*">
        <Input
          size="lg"
          type="password"
          autoComplete={mode === "signup" ? "new-password" : "current-password"}
          value={password}
          error={Boolean(errorMessage)}
          onChange={(event) => setPassword(event.target.value)}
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

      {errorMessage ? (
        <p role="alert" className="font-body text-sm text-danger">
          {errorMessage}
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
