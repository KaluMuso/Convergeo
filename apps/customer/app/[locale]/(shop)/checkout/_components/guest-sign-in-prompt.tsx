"use client";

import { LinkButton } from "@vergeo/ui/src/link-button";
import Link from "next/link";

export type GuestSignInPromptLabels = {
  title: string;
  body: string;
  signIn: string;
  createAccount: string;
};

/** The "Sign in to check out" prompt: sign in or sign up, then come straight back to checkout. */
export function GuestSignInPrompt({
  locale,
  labels,
  heading: Heading = "h1",
}: {
  locale: string;
  labels: GuestSignInPromptLabels;
  /** Use h2 where the page already has an h1. */
  heading?: "h1" | "h2";
}) {
  return (
    <section className="space-y-4" data-testid="checkout-guest-gate">
      <Heading className="font-display text-h2 text-display-ink">{labels.title}</Heading>
      <p className="font-body text-sm text-text">{labels.body}</p>
      <GuestSignInLinks locale={locale} labels={labels} />
    </section>
  );
}

/** Sign in and create account links that return to checkout. Same links whatever the reason. */
export function GuestSignInLinks({
  locale,
  labels,
}: {
  locale: string;
  labels: Pick<GuestSignInPromptLabels, "signIn" | "createAccount">;
}) {
  const next = encodeURIComponent(`/${locale}/checkout`);
  return (
    <div
      className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-4"
      data-testid="checkout-guest-links"
    >
      <LinkButton href={`/${locale}/login?next=${next}`} LinkComponent={Link}>
        {labels.signIn}
      </LinkButton>
      <Link
        href={`/${locale}/signup?next=${next}`}
        className="inline-flex min-h-11 items-center justify-center font-body text-sm font-medium text-primary underline-offset-2 hover:underline"
      >
        {labels.createAccount}
      </Link>
    </div>
  );
}
