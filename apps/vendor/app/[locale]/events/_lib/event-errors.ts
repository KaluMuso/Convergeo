import { ApiError } from "@vergeo/config";

type Translator = { (key: string): string; has: (key: string) => boolean };

const PREFIX = "vendor.";

/** The API's reason in the organiser's language, or null when we have no words for it. */
export function apiReason(caught: unknown, t: Translator): string | null {
  const key = caught instanceof ApiError ? caught.details.message_key : null;
  if (typeof key === "string" && key.startsWith(PREFIX)) {
    const local = key.slice(PREFIX.length);
    if (t.has(local)) {
      return t(local);
    }
  }
  return null;
}

export function eventErrorText(caught: unknown, t: Translator, fallbackKey: string): string {
  return apiReason(caught, t) ?? t(fallbackKey);
}
