"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { SignOutButton } from "./sign-out-button";

export type AccountNavLabels = {
  ariaLabel: string;
  overview: string;
  orders: string;
  returns: string;
  rewards: string;
  tickets: string;
  jobs: string;
  quotes: string;
  enquiries: string;
  saved: string;
  following: string;
  people?: string;
  addresses: string;
  preferences: string;
  profile: string;
  privacy: string;
  business: string;
  signOut: string;
  signingOut: string;
};

type AccountNavProps = {
  locale: string;
  labels: AccountNavLabels;
  showPeople?: boolean;
  /** Off when ``loyalty_points`` is disabled — the rewards route intentionally 404s. */
  showRewards?: boolean;
  showSaved?: boolean;
  showBusiness?: boolean;
  /** Off while `events_live` is off. */
  showTickets?: boolean;
  /** Off while `services_live` is off. Jobs and product quotes share that flag. */
  showJobs?: boolean;
  showQuotes?: boolean;
};

type NavItem = {
  key: keyof Omit<AccountNavLabels, "ariaLabel" | "signOut" | "signingOut">;
  href: (locale: string) => string;
};

const NAV_ITEMS: NavItem[] = [
  { key: "overview", href: (locale) => `/${locale}/account` },
  { key: "orders", href: (locale) => `/${locale}/account/orders` },
  {
    key: "returns",
    href: (locale) => `/${locale}/account/orders?from=returns`,
  },
  { key: "rewards", href: (locale) => `/${locale}/account/rewards` },
  { key: "tickets", href: (locale) => `/${locale}/account/tickets` },
  { key: "jobs", href: (locale) => `/${locale}/account/jobs` },
  { key: "quotes", href: (locale) => `/${locale}/account/quotes` },
  { key: "enquiries", href: (locale) => `/${locale}/account/enquiries` },
  { key: "saved", href: (locale) => `/${locale}/wishlist` },
  { key: "following", href: (locale) => `/${locale}/account/following` },
  { key: "people", href: (locale) => `/${locale}/account/people/contacts` },
  { key: "addresses", href: (locale) => `/${locale}/account/addresses` },
  { key: "preferences", href: (locale) => `/${locale}/account/preferences` },
  { key: "profile", href: (locale) => `/${locale}/account/profile` },
  { key: "business", href: (locale) => `/${locale}/account/business` },
  { key: "privacy", href: (locale) => `/${locale}/account/privacy` },
];

type ScrollFade = { left: boolean; right: boolean };

function isActivePath(
  pathname: string,
  href: string,
  key: NavItem["key"],
  fromReturns: boolean,
): boolean {
  if (key === "overview") {
    return pathname === href || pathname === `${href}/`;
  }
  if (key === "returns") {
    return pathname.includes("/account/orders") && fromReturns;
  }
  const baseHref = href.split("?")[0] ?? href;
  if (key === "orders" && fromReturns) {
    return false;
  }
  return pathname === baseHref || pathname.startsWith(`${baseHref}/`);
}

export function AccountNav({
  locale,
  labels,
  showPeople = false,
  showRewards = false,
  showSaved = true,
  showBusiness = true,
  showTickets = false,
  showJobs = false,
  showQuotes = false,
}: AccountNavProps) {
  const pathname = usePathname() ?? `/${locale}/account`;
  const fromReturns = useSearchParams()?.get("from") === "returns";
  const scrollerRef = useRef<HTMLDivElement>(null);
  const [scrollFade, setScrollFade] = useState<ScrollFade>({
    left: false,
    right: false,
  });

  // Mouse drag-to-scroll (touch already scrolls natively). A drag past the
  // threshold swallows the click that follows so it never opens a tab.
  const dragRef = useRef({
    active: false,
    startX: 0,
    startLeft: 0,
    moved: false,
  });

  const onPointerDown = useCallback((event: React.PointerEvent<HTMLDivElement>) => {
    if (event.pointerType !== "mouse" || event.button !== 0) {
      return;
    }
    const el = scrollerRef.current;
    if (!el) {
      return;
    }
    dragRef.current = {
      active: true,
      startX: event.clientX,
      startLeft: el.scrollLeft,
      moved: false,
    };
  }, []);

  const onPointerMove = useCallback((event: React.PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    const el = scrollerRef.current;
    if (!drag.active || !el) {
      return;
    }
    const dx = event.clientX - drag.startX;
    if (!drag.moved && Math.abs(dx) > 5) {
      drag.moved = true;
    }
    if (drag.moved) {
      el.scrollLeft = drag.startLeft - dx;
    }
  }, []);

  const endDrag = useCallback(() => {
    dragRef.current.active = false;
  }, []);

  const onClickCapture = useCallback((event: React.MouseEvent<HTMLDivElement>) => {
    if (dragRef.current.moved) {
      event.preventDefault();
      event.stopPropagation();
      dragRef.current.moved = false;
    }
  }, []);

  const nudge = useCallback((direction: 1 | -1) => {
    const el = scrollerRef.current;
    if (el) {
      el.scrollBy({
        left: direction * Math.max(120, el.clientWidth * 0.6),
        behavior: "smooth",
      });
    }
  }, []);

  const updateScrollFade = useCallback(() => {
    const el = scrollerRef.current;
    if (!el) {
      return;
    }
    const isWide =
      typeof window.matchMedia === "function" && window.matchMedia("(min-width: 1024px)").matches;
    if (isWide) {
      setScrollFade({ left: false, right: false });
      return;
    }
    const { scrollLeft, scrollWidth, clientWidth } = el;
    setScrollFade({
      left: scrollLeft > 2,
      right: scrollLeft + clientWidth < scrollWidth - 2,
    });
  }, []);

  useEffect(() => {
    const el = scrollerRef.current;
    if (!el) {
      return;
    }
    const active = el.querySelector<HTMLElement>('[aria-current="page"]');
    if (active && typeof active.scrollIntoView === "function") {
      active.scrollIntoView({
        inline: "center",
        block: "nearest",
        behavior: "auto",
      });
    }
    updateScrollFade();
    el.addEventListener("scroll", updateScrollFade, { passive: true });
    const onResize = () => updateScrollFade();
    window.addEventListener("resize", onResize);
    const observer =
      typeof ResizeObserver !== "undefined" ? new ResizeObserver(() => updateScrollFade()) : null;
    observer?.observe(el);
    return () => {
      el.removeEventListener("scroll", updateScrollFade);
      window.removeEventListener("resize", onResize);
      observer?.disconnect();
    };
  }, [pathname, fromReturns, updateScrollFade]);

  return (
    <nav aria-label={labels.ariaLabel} className="mb-6" data-testid="account-nav">
      <div className="relative max-lg:-mx-4 max-lg:px-4">
        {scrollFade.left ? (
          <>
            <div
              aria-hidden
              className="pointer-events-none absolute inset-y-0 left-0 z-[1] w-8 bg-gradient-to-r from-bg via-bg/80 to-transparent"
              data-testid="account-nav-fade-left"
            />
            <button
              type="button"
              tabIndex={-1}
              aria-hidden
              onClick={() => nudge(-1)}
              className="absolute inset-y-0 left-0 z-[2] flex min-h-11 w-11 items-center justify-start bg-gradient-to-r from-bg via-bg/90 to-transparent text-text lg:hidden"
              data-testid="account-nav-arrow-left"
            >
              <svg
                aria-hidden
                viewBox="0 0 24 24"
                width="18"
                height="18"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.5"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d="M15 6l-6 6 6 6" />
              </svg>
            </button>
          </>
        ) : null}
        {scrollFade.right ? (
          <>
            <div
              aria-hidden
              className="pointer-events-none absolute inset-y-0 right-0 z-[1] w-8 bg-gradient-to-l from-bg via-bg/80 to-transparent"
              data-testid="account-nav-fade-right"
            />
            <button
              type="button"
              tabIndex={-1}
              aria-hidden
              onClick={() => nudge(1)}
              className="absolute inset-y-0 right-0 z-[2] flex min-h-11 w-11 items-center justify-end bg-gradient-to-l from-bg via-bg/90 to-transparent text-text lg:hidden"
              data-testid="account-nav-arrow-right"
            >
              <svg
                aria-hidden
                viewBox="0 0 24 24"
                width="18"
                height="18"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.5"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d="M9 6l6 6-6 6" />
              </svg>
            </button>
          </>
        ) : null}
        <div
          ref={scrollerRef}
          data-testid="account-nav-rail"
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={endDrag}
          onPointerLeave={endDrag}
          onPointerCancel={endDrag}
          onClickCapture={onClickCapture}
          onDragStart={(event) => event.preventDefault()}
          className="flex cursor-grab touch-pan-x select-none gap-2 overflow-x-auto overscroll-x-contain pb-1 active:cursor-grabbing [-ms-overflow-style:none] [scrollbar-width:none] [&::-webkit-scrollbar]:hidden flex-nowrap lg:gap-1.5"
        >
          {NAV_ITEMS.map((item) => {
            if (item.key === "rewards" && !showRewards) {
              return null;
            }
            if (item.key === "saved" && !showSaved) {
              return null;
            }
            if (item.key === "business" && !showBusiness) {
              return null;
            }
            if (item.key === "people" && (!showPeople || !labels.people)) {
              return null;
            }
            if (item.key === "tickets" && !showTickets) {
              return null;
            }
            if (item.key === "jobs" && !showJobs) {
              return null;
            }
            if (item.key === "quotes" && !showQuotes) {
              return null;
            }
            const href = item.href(locale);
            const isActive = isActivePath(pathname, href, item.key, fromReturns);

            return (
              <Link
                key={item.key}
                href={href}
                aria-current={isActive ? "page" : undefined}
                className={[
                  "inline-flex min-h-11 shrink-0 items-center whitespace-nowrap rounded px-4 text-sm font-medium lg:px-2.5",
                  "transition-colors duration-fast ease-std motion-reduce:transition-none",
                  isActive
                    ? "bg-primary text-surface"
                    : "border border-border bg-surface text-text hover:bg-bg-2",
                ].join(" ")}
              >
                {labels[item.key]}
              </Link>
            );
          })}
          <SignOutButton locale={locale} label={labels.signOut} loadingLabel={labels.signingOut} />
        </div>
      </div>
    </nav>
  );
}
