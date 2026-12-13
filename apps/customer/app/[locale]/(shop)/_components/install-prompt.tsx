"use client";

import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useRef, useState } from "react";

import { getCartItemCount, useCartStore } from "./cart/cart-store";

/**
 * PWA install sheet (flag `pwa_install_prompt`) + safe SW-update prompt.
 *
 * Install: engagement-gated (2nd shop visit or after add-to-cart), Android via
 * `beforeinstallprompt`, iOS Safari how-to, 30-day dismiss, never on
 * checkout/payment routes. Update path is unchanged from M16-P02.
 */

/** localStorage key holding the last time the install CTA was dismissed. */
export const INSTALL_DISMISS_KEY = "vergeo:pwa-install-dismissed-at";
/** Shop visit counter for engagement gating (persisted across sessions). */
export const VISIT_COUNT_KEY = "vergeo:pwa-shop-visit-count";
/** Set once the visitor has ever had cart lines (add-to-cart engagement). */
export const CART_ENGAGED_KEY = "vergeo:pwa-cart-engaged";
/** Minimum gap before re-prompting after a dismissal (30 days). */
export const INSTALL_REPROMPT_MS = 30 * 24 * 60 * 60 * 1000;
export const MIN_VISITS_FOR_INSTALL = 2;

/** Frequency cap: show only if never dismissed, or the cap window has elapsed. */
export function shouldShowInstallPrompt(lastDismissedAt: number | null, now: number): boolean {
  if (lastDismissedAt === null || Number.isNaN(lastDismissedAt)) {
    return true;
  }
  return now - lastDismissedAt >= INSTALL_REPROMPT_MS;
}

/** Engagement: second visit or any prior add-to-cart signal. */
export function shouldShowForEngagement(visitCount: number, cartEngaged: boolean): boolean {
  return visitCount >= MIN_VISITS_FOR_INSTALL || cartEngaged;
}

/** Never surface install UI on checkout, cart, or payment steps. */
export function isInstallBlockedRoute(pathname: string): boolean {
  return (
    /\/cart(\/|$)/.test(pathname) ||
    /\/checkout(\/|$)/.test(pathname) ||
    /\/pay(\/|$)/.test(pathname)
  );
}

export function isStandalonePwa(): boolean {
  if (typeof window === "undefined") return false;
  const nav = window.navigator as Navigator & { standalone?: boolean };
  const standaloneMedia =
    typeof window.matchMedia === "function"
      ? window.matchMedia("(display-mode: standalone)").matches
      : false;
  return standaloneMedia || nav.standalone === true;
}

/** iOS Safari (not Chrome/Firefox on iOS, not already installed). */
export function isIosSafariForInstall(): boolean {
  if (typeof navigator === "undefined") return false;
  const ua = navigator.userAgent;
  const isIos = /iphone|ipad|ipod/i.test(ua);
  if (!isIos || isStandalonePwa()) return false;
  return !/crios|fxios|edgios|opr\//i.test(ua);
}

export function readVisitCount(): number {
  try {
    const raw = window.localStorage.getItem(VISIT_COUNT_KEY);
    const n = raw === null ? 0 : Number.parseInt(raw, 10);
    return Number.isNaN(n) ? 0 : n;
  } catch {
    return 0;
  }
}

export function bumpVisitCount(): number {
  const next = readVisitCount() + 1;
  try {
    window.localStorage.setItem(VISIT_COUNT_KEY, String(next));
  } catch {
    // Ignore — gating may fall back to cart engagement only.
  }
  return next;
}

export function readCartEngaged(): boolean {
  try {
    return window.localStorage.getItem(CART_ENGAGED_KEY) === "1";
  } catch {
    return false;
  }
}

export function markCartEngaged(): void {
  try {
    window.localStorage.setItem(CART_ENGAGED_KEY, "1");
  } catch {
    // Ignore.
  }
}

/** Ask a waiting service worker to activate — the app then reloads on takeover. */
export function promptSkipWaiting(registration: ServiceWorkerRegistration): void {
  registration.waiting?.postMessage({ type: "SKIP_WAITING" });
}

type BeforeInstallPromptEvent = Event & {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
};

function readLastDismissed(): number | null {
  try {
    const raw = window.localStorage.getItem(INSTALL_DISMISS_KEY);
    return raw === null ? null : Number.parseInt(raw, 10);
  } catch {
    return null;
  }
}

export type PwaShopPromptsProps = {
  /** Server-read `feature_flags.pwa_install_prompt` (default OFF). */
  installEnabled: boolean;
};

export function PwaShopPrompts({ installEnabled }: PwaShopPromptsProps) {
  const t = useTranslations("common.install");
  const pathname = usePathname() ?? "";
  const deferredRef = useRef<BeforeInstallPromptEvent | null>(null);
  const [installMode, setInstallMode] = useState<"android" | "ios" | null>(null);
  const [updateVisible, setUpdateVisible] = useState(false);
  const updateRegRef = useRef<ServiceWorkerRegistration | null>(null);
  const { cart } = useCartStore();
  const [visitCount, setVisitCount] = useState(0);
  const [cartEngaged, setCartEngaged] = useState(false);

  const routeBlocked = isInstallBlockedRoute(pathname);
  const engaged = shouldShowForEngagement(visitCount, cartEngaged);
  const dismissOk = shouldShowInstallPrompt(readLastDismissed(), Date.now());
  const installVisible =
    installEnabled &&
    !routeBlocked &&
    engaged &&
    dismissOk &&
    installMode !== null &&
    !isStandalonePwa();

  useEffect(() => {
    if (!installEnabled) return;
    setVisitCount(bumpVisitCount());
    setCartEngaged(readCartEngaged());
  }, [installEnabled]);

  useEffect(() => {
    if (!installEnabled) return;
    if (readCartEngaged()) {
      setCartEngaged(true);
      return;
    }
    if (getCartItemCount(cart) > 0) {
      markCartEngaged();
      setCartEngaged(true);
    }
  }, [installEnabled, cart]);

  useEffect(() => {
    if (!installEnabled || routeBlocked || !engaged || !dismissOk) return;
    if (isIosSafariForInstall()) {
      setInstallMode((mode) => mode ?? "ios");
    }
  }, [installEnabled, routeBlocked, engaged, dismissOk]);

  // Android install prompt capture.
  useEffect(() => {
    if (!installEnabled) return;
    const onBeforeInstall = (event: Event) => {
      event.preventDefault();
      deferredRef.current = event as BeforeInstallPromptEvent;
      if (
        !isInstallBlockedRoute(window.location.pathname) &&
        shouldShowForEngagement(readVisitCount(), readCartEngaged()) &&
        shouldShowInstallPrompt(readLastDismissed(), Date.now()) &&
        !isStandalonePwa()
      ) {
        setInstallMode("android");
      }
    };
    window.addEventListener("beforeinstallprompt", onBeforeInstall);
    return () => window.removeEventListener("beforeinstallprompt", onBeforeInstall);
  }, [installEnabled]);

  // Safe SW-update detection (never silently activates a new worker).
  useEffect(() => {
    if (typeof navigator === "undefined" || !("serviceWorker" in navigator)) {
      return;
    }
    let reloading = false;
    const onControllerChange = () => {
      if (reloading) return;
      reloading = true;
      window.location.reload();
    };
    navigator.serviceWorker.addEventListener("controllerchange", onControllerChange);

    void navigator.serviceWorker.getRegistration().then((registration) => {
      if (!registration) return;
      updateRegRef.current = registration;
      if (registration.waiting) {
        setUpdateVisible(true);
      }
      registration.addEventListener("updatefound", () => {
        const installing = registration.installing;
        if (!installing) return;
        installing.addEventListener("statechange", () => {
          if (installing.state === "installed" && navigator.serviceWorker.controller) {
            updateRegRef.current = registration;
            setUpdateVisible(true);
          }
        });
      });
    });

    return () => {
      navigator.serviceWorker.removeEventListener("controllerchange", onControllerChange);
    };
  }, []);

  const dismissInstall = useCallback(() => {
    try {
      window.localStorage.setItem(INSTALL_DISMISS_KEY, String(Date.now()));
    } catch {
      // Ignore storage failures — worst case we ask again next visit.
    }
    setInstallMode(null);
  }, []);

  const install = useCallback(async () => {
    const deferred = deferredRef.current;
    setInstallMode(null);
    if (!deferred) return;
    await deferred.prompt();
    await deferred.userChoice;
    deferredRef.current = null;
  }, []);

  const applyUpdate = useCallback(() => {
    const registration = updateRegRef.current;
    setUpdateVisible(false);
    if (registration) {
      promptSkipWaiting(registration);
    }
  }, []);

  if (!installVisible && !updateVisible) {
    return null;
  }

  return (
    <div
      className="pointer-events-none fixed inset-x-0 bottom-0 z-50 mx-auto w-full max-w-[360px] p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]"
      aria-live="polite"
    >
      {updateVisible ? (
        <div className="pointer-events-auto v-glass v-glass--card flex flex-col gap-2 rounded-xl p-4">
          <p className="text-body font-medium text-text">{t("updateBody")}</p>
          <button
            type="button"
            onClick={applyUpdate}
            className="inline-flex min-h-11 items-center justify-center rounded bg-primary px-4 text-body font-medium text-[var(--primary-btn-fg)]"
          >
            {t("updateAction")}
          </button>
        </div>
      ) : installMode === "ios" ? (
        <div
          className="pointer-events-auto v-glass v-glass--card flex flex-col gap-2 rounded-xl p-4"
          role="dialog"
          aria-labelledby="pwa-ios-install-title"
        >
          <p id="pwa-ios-install-title" className="text-body font-medium text-text">
            {t("iosTitle")}
          </p>
          <p className="text-sm text-text-2">{t("iosLead")}</p>
          <ol className="list-decimal space-y-1 ps-4 text-sm text-text-2">
            <li>{t("iosStepShare")}</li>
            <li>{t("iosStepAdd")}</li>
          </ol>
          <button
            type="button"
            onClick={dismissInstall}
            className="mt-1 inline-flex min-h-11 items-center justify-center rounded bg-primary px-4 text-body font-medium text-[var(--primary-btn-fg)]"
          >
            {t("iosGotIt")}
          </button>
        </div>
      ) : (
        <div className="pointer-events-auto v-glass v-glass--card flex flex-col gap-2 rounded-xl p-4">
          <p className="text-body font-medium text-text">{t("title")}</p>
          <p className="text-sm text-text-2">{t("body")}</p>
          <div className="mt-1 flex gap-2">
            <button
              type="button"
              onClick={() => void install()}
              className="inline-flex min-h-11 flex-1 items-center justify-center rounded bg-primary px-4 text-body font-medium text-[var(--primary-btn-fg)]"
            >
              {t("action")}
            </button>
            <button
              type="button"
              onClick={dismissInstall}
              className="inline-flex min-h-11 items-center justify-center rounded border border-border px-4 text-body font-medium text-text"
            >
              {t("dismiss")}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export default PwaShopPrompts;
