"use client";

import { useSession } from "../../../lib/customer-session";
import { SecondaryLink } from "../../../lib/secondary-link";

type FooterDisplayPreferencesProps = {
  locale: string;
  label: string;
};

/**
 * Footer link to the account's display preferences. That page needs a signed-in
 * account, so a guest would only land on the sign-in page: show it to signed-in
 * visitors only. Server render and first paint show nothing (the guest default).
 */
export function FooterDisplayPreferences({ locale, label }: FooterDisplayPreferencesProps) {
  const { session } = useSession({ defer: true });
  if (!session) {
    return null;
  }
  return (
    <p className="m-0 text-micro" style={{ color: "var(--panel-muted)" }}>
      <SecondaryLink
        href={`/${locale}/account/preferences`}
        className="inline-flex min-h-11 items-center underline-offset-2 hover:underline"
        style={{ color: "var(--panel-muted)" }}
      >
        {label}
      </SecondaryLink>
    </p>
  );
}
