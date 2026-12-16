"use client";

import { usePathname } from "next/navigation";
import { useEffect, useState, type ComponentType, type ReactNode } from "react";

import type { FloatingActionsLabels } from "./floating-actions";

type Props = {
  locale: string;
  labels: FloatingActionsLabels;
  footer: ReactNode;
  showAskVergeo?: boolean;
};

function isHomePath(pathname: string, locale: string): boolean {
  return pathname === `/${locale}` || pathname === `/${locale}/`;
}

function isAuthPath(pathname: string): boolean {
  return /^\/[^/]+\/(login|signup|otp|welcome|reset-password)(\/|$)/.test(pathname);
}

/**
 * Loads the floating Ask Vergeo / footer-toggle stack after the browser is
 * idle so it never competes with LCP or counts toward first-load JS.
 * Until then the footer renders inline (off home) exactly as before.
 */
type FloatingActionsModule = {
  FloatingActions: ComponentType<Props & { inlineFooter?: boolean }>;
};

export function LazyFloatingActions({ locale, labels, footer, showAskVergeo = true }: Props) {
  const pathname = usePathname() ?? `/${locale}`;
  const [Loaded, setLoaded] = useState<FloatingActionsModule["FloatingActions"] | null>(null);

  useEffect(() => {
    let cancelled = false;
    const load = () => {
      void import("./floating-actions").then((mod: FloatingActionsModule) => {
        if (!cancelled) setLoaded(() => mod.FloatingActions);
      });
    };
    const w = window as Window & {
      requestIdleCallback?: (cb: () => void, opts?: { timeout: number }) => number;
      cancelIdleCallback?: (id: number) => void;
    };
    let idle: number | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    if (typeof w.requestIdleCallback === "function") {
      idle = w.requestIdleCallback(load, { timeout: 2500 });
    } else {
      timer = setTimeout(load, 1200);
    }
    return () => {
      cancelled = true;
      if (idle !== undefined) w.cancelIdleCallback?.(idle);
      if (timer !== undefined) clearTimeout(timer);
    };
  }, []);

  const renderInlineFooter = !isHomePath(pathname, locale) && !isAuthPath(pathname);

  return (
    <>
      {renderInlineFooter ? footer : null}
      {Loaded ? (
        <Loaded
          locale={locale}
          labels={labels}
          footer={footer}
          inlineFooter={!renderInlineFooter}
          showAskVergeo={showAskVergeo}
        />
      ) : null}
    </>
  );
}
