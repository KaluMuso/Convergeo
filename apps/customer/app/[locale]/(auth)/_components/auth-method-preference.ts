const AUTH_METHOD_QUERY = "method";
const AUTH_METHOD_STORAGE_KEY = "vergeo5_auth_signin_method";

export type AuthSigninMethod = "phone" | "email";

function readStoredAuthMethod(): AuthSigninMethod | null {
  try {
    const value = window.localStorage.getItem(AUTH_METHOD_STORAGE_KEY);
    if (value === "phone" || value === "email") return value;
  } catch {
    // Private mode / blocked storage
  }
  return null;
}

export function persistAuthMethod(method: AuthSigninMethod): void {
  try {
    window.localStorage.setItem(AUTH_METHOD_STORAGE_KEY, method);
  } catch {
    // Best-effort only
  }
}

/** Resolves tab from URL `?method=` and stored preference; phone only when OTP is live. */
export function resolveAuthSigninMethod(options: {
  otpEnabled: boolean;
  phoneEnabled?: boolean;
  defaultWhenOtpOn?: AuthSigninMethod;
}): AuthSigninMethod {
  const { otpEnabled, phoneEnabled = true, defaultWhenOtpOn = "phone" } = options;
  if (!phoneEnabled || !otpEnabled) {
    return "email";
  }

  if (typeof window === "undefined") {
    return defaultWhenOtpOn;
  }

  const queryMethod = new URLSearchParams(window.location.search).get(AUTH_METHOD_QUERY);
  if (queryMethod === "email") return "email";
  if (queryMethod === "phone") return "phone";

  const stored = readStoredAuthMethod();
  if (stored) return stored;

  return defaultWhenOtpOn;
}
