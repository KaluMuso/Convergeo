import { ApiError } from "@vergeo/config";

type Translator = { (key: string): string; has: (key: string) => boolean };

const PREFIX = "vendor.events.errors.";

/** The API's reason in the organiser's language, or the fallback when we have no words for it. */
export function eventErrorText(caught: unknown, t: Translator, fallbackKey: string): string {
  const key = caught instanceof ApiError ? caught.details.message_key : null;
  if (typeof key === "string" && key.startsWith(PREFIX)) {
    const local = `events.errors.${key.slice(PREFIX.length)}`;
    if (t.has(local)) {
      return t(local);
    }
  }
  return t(fallbackKey);
}
