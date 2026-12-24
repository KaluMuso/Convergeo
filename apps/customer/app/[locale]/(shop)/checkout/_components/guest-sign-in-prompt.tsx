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
}: {
  locale: string;
  labels: GuestSignInPromptLabels;
}) {
  const next = encodeURIComponent(`/${locale}/checkout`);
  return (
    <section className="space-y-4" data-testid="checkout-guest-gate">
      <h1 className="font-display text-h2 text-display-ink">{labels.title}</h1>
      <p className="font-body text-sm text-text">{labels.body}</p>
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-4">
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
    </section>
  );
}
