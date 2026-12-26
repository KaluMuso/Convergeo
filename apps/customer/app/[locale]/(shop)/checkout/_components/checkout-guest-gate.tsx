"use client";

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";

import { useSession } from "../../../../../lib/customer-session";

import { GuestSignInPrompt } from "./guest-sign-in-prompt";

type CheckoutGuestGateProps = {
  locale: string;
  title: string;
  body: string;
  signIn: string;
  createAccount: string;
  loading: string;
  /** Link text shown while the cart is read, so a buyer is never left at a dead end. */
  browse: string;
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
  browse,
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
      <div className="space-y-2">
        <p role="status" className="font-body text-sm text-text-2">
          {loading}
        </p>
        <Link
          href={`/${locale}`}
          className="inline-flex min-h-11 items-center font-body text-sm font-medium text-primary underline-offset-2 hover:underline"
        >
          {browse}
        </Link>
      </div>
    );
  }

  return <GuestSignInPrompt locale={locale} labels={{ title, body, signIn, createAccount }} />;
}
