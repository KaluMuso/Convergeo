"use client";

import { chromeClass } from "@vergeo/ui/src/chrome";
import { LinkButton } from "@vergeo/ui/src/link-button";
import Link from "next/link";
import { useEffect, useState, type RefObject } from "react";

export type ServiceStickyCtaProps = {
  observeRef: RefObject<HTMLElement | null>;
  /**
   * Where the button leads: the booking card on this page, or the post-a-job form. The bar
   * never books by itself, so there is one place on the page that can create a booking.
   */
  href: string;
  cta: string;
  priceLine: string;
  ariaLabel: string;
};

export function ServiceStickyCta({
  observeRef,
  href,
  cta,
  priceLine,
  ariaLabel,
}: ServiceStickyCtaProps) {
  const [sidebarOutOfView, setSidebarOutOfView] = useState(false);

  useEffect(() => {
    const target = observeRef.current;
    if (!target || typeof IntersectionObserver === "undefined") {
      return;
    }
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (!entry) {
          return;
        }
        setSidebarOutOfView(!entry.isIntersecting);
      },
      { root: null, threshold: 0.1, rootMargin: "0px 0px -72px 0px" },
    );
    observer.observe(target);
    return () => observer.disconnect();
  }, [observeRef]);

  if (!sidebarOutOfView) {
    return null;
  }

  return (
    <aside
      data-testid="service-sticky-cta"
      data-bottom-bar
      aria-label={ariaLabel}
      className={`fixed inset-x-0 z-40 p-3 lg:hidden ${chromeClass("bottom")}`}
      style={{ bottom: "calc(3.5rem + env(safe-area-inset-bottom, 0px))" }}
    >
      <div className="mx-auto flex w-full max-w-[1400px] items-center gap-3">
        <p className="min-w-0 flex-1 truncate text-sm font-semibold text-text">{priceLine}</p>
        <LinkButton
          href={href}
          variant="primary"
          className="min-h-11 shrink-0 rounded-md px-4 text-sm font-semibold"
          LinkComponent={Link}
        >
          {cta}
        </LinkButton>
      </div>
    </aside>
  );
}
