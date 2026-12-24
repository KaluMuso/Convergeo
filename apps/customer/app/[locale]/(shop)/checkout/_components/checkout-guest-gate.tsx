"use client";

import { LinkButton } from "@vergeo/ui/src/link-button";
import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";

import { useSession } from "../../../../../lib/customer-session";

type CheckoutGuestGateProps = {
  locale: string;
  title: string;
  body: string;
  signIn: string;
  createAccount: string;
  loading: string;
  /** The ordinary empty-cart state. */
  empty: ReactNode;
  /** The checkout itself, which has its own loading and error states. */
  checkout: ReactNode;
};

type GuestCart = "reading" | "has-lines" | "empty" | "unknown";

/**
 * Shown when the server saw neither a session nor any cart lines. The guest cart cookie
 * is only sent to the API host, so the browser has to check before we say "empty".
 */
export function CheckoutGuestGate({
  locale,
  title,
  body,
  signIn,
  createAccount,
  loading,
  empty,
  checkout,
}: CheckoutGuestGateProps) {
  const { session, loading: sessionLoading } = useSession();
  const signedOut = !sessionLoading && !session;
  const [cart, setCart] = useState<GuestCart>("reading");

  useEffect(() => {
    if (!signedOut) return;
    let active = true;
    void import("../../_components/cart/mini-cart-drawer")
      .then(({ refreshCart }) => refreshCart())
      .then((result) => {
        if (!active) return;
        if (!result) {
          setCart("unknown");
          return;
        }
        const lines = result.items.length + (result.ticket_lines?.length ?? 0);
        setCart(lines > 0 ? "has-lines" : "empty");
      })
      .catch(() => {
        if (active) setCart("unknown");
      });
    return () => {
      active = false;
    };
  }, [signedOut]);

  // A session the server missed, or a cart we could not read: never claim it is empty.
  if (session || (signedOut && cart === "unknown")) return checkout;
  if (signedOut && cart === "empty") return empty;
  if (!signedOut || cart === "reading") {
    return (
      <p role="status" className="min-h-svh font-body text-sm text-text-2">
        {loading}
      </p>
    );
  }

  const next = encodeURIComponent(`/${locale}/checkout`);
  return (
    <section className="space-y-4" data-testid="checkout-guest-gate">
      <h1 className="font-display text-h2 text-display-ink">{title}</h1>
      <p className="font-body text-sm text-text">{body}</p>
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-4">
        <LinkButton href={`/${locale}/login?next=${next}`} LinkComponent={Link}>
          {signIn}
        </LinkButton>
        <Link
          href={`/${locale}/signup?next=${next}`}
          className="inline-flex min-h-11 items-center justify-center font-body text-sm font-medium text-primary underline-offset-2 hover:underline"
        >
          {createAccount}
        </Link>
      </div>
    </section>
  );
}
