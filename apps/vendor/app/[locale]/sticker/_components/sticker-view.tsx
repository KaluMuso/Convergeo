"use client";

import { useSession } from "@vergeo/auth/use-session";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { getVendorStorefrontUrl } from "../../../../lib/customer-app";
import {
  buildStickerUrl,
  canPrintSticker,
  displayStickerAddress,
  STICKER_LOCALE,
  STICKER_SIZES,
  type StickerSize,
} from "../../../../lib/shop-sticker";
import { VendorEmptyState, VendorErrorState } from "../../_components/async-state";
import { VendorPageSkeleton } from "../../_components/page-skeleton";
import { vendorErrorMessageKey, vendorProfileLoadOutcome } from "../../_lib/vendor-errors";
import { Button } from "../../listings/new/_lib/ui";
import { createProfileClient, type VendorProfile } from "../../profile/_lib/profile-client";

import { StickerSheet } from "./sticker-sheet";

/**
 * Print rules: only the sheet is visible on paper (the vendor shell, nav and controls are hidden
 * by visibility, which works whatever the shell looks like). The sheet is deliberately plain
 * black on white and ignores theme tokens, like the QR itself: a printed sticker must scan.
 */
function printCss(size: StickerSize): string {
  // The page is exactly the sticker size with no margin, so the fixed-size sheet fills one page.
  return `
@media print {
  @page { size: ${size === "a5" ? "A5" : "A6"} portrait; margin: 0; }
  body * { visibility: hidden !important; }
  .sticker-sheet, .sticker-sheet * { visibility: visible !important; }
  .sticker-sheet { position: absolute; left: 0; top: 0; margin: 0 !important; box-shadow: none !important; border: 0 !important; break-inside: avoid; }
}
`;
}

export function StickerView() {
  const t = useTranslations("vendor");
  const tCommon = useTranslations("common");
  const params = useParams<{ locale: string }>();
  const locale = params.locale ?? "en";
  const { session, loading: sessionLoading } = useSession();
  const [profile, setProfile] = useState<VendorProfile | null>(null);
  const [fetching, setFetching] = useState(true);
  const [loadErrorKey, setLoadErrorKey] = useState<string | null>(null);
  const [loadOutcome, setLoadOutcome] = useState<"no_shop" | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [size, setSize] = useState<StickerSize>("a5");

  const hasSession = Boolean(session?.access_token);
  const tokenRef = useRef<string | null>(null);
  tokenRef.current = session?.access_token ?? null;
  const getToken = useCallback(() => tokenRef.current, []);
  const profileClient = useMemo(() => createProfileClient(getToken), [getToken]);

  useEffect(() => {
    if (sessionLoading) {
      return;
    }
    if (!hasSession) {
      setFetching(false);
      return;
    }
    let cancelled = false;
    setFetching(true);
    setLoadErrorKey(null);
    setLoadOutcome(null);
    void profileClient
      .getProfile()
      .then((loaded) => {
        if (!cancelled) {
          setProfile(loaded);
        }
      })
      .catch((caught: unknown) => {
        if (cancelled) {
          return;
        }
        setProfile(null);
        const outcome = vendorProfileLoadOutcome(caught);
        if (outcome === "no_shop") {
          setLoadOutcome("no_shop");
        } else if (outcome === "auth") {
          setLoadErrorKey("profile.errors.authRequired");
        } else {
          setLoadErrorKey(vendorErrorMessageKey(caught, "profile"));
        }
      })
      .finally(() => {
        if (!cancelled) {
          setFetching(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [hasSession, profileClient, reloadKey, sessionLoading]);

  if (sessionLoading || fetching) {
    return <VendorPageSkeleton />;
  }

  if (!hasSession) {
    return (
      <VendorEmptyState
        illustration="welcome-shop"
        title={t("profile.errors.authRequired")}
        body={t("profile.errors.retryHint")}
        action={
          <Link
            className="press-scale inline-flex min-h-11 items-center justify-center rounded-xl bg-primary px-4 text-sm font-semibold text-[var(--primary-btn-fg)]"
            href={`/${locale}/login`}
          >
            {t("profile.actions.signIn")}
          </Link>
        }
        data-testid="sticker-sign-in"
      />
    );
  }

  if (loadOutcome === "no_shop") {
    return (
      <VendorEmptyState
        illustration="welcome-shop"
        title={t("profile.empty.noShop.title")}
        body={t("profile.empty.noShop.body")}
        data-testid="sticker-no-shop"
      />
    );
  }

  if (loadErrorKey || !profile) {
    return (
      <VendorErrorState
        title={t((loadErrorKey ?? "profile.errors.loadFailed") as "profile.errors.loadFailed")}
        body={t("profile.errors.retryHint")}
        retryLabel={tCommon("common.retry")}
        onRetry={() => setReloadKey((value) => value + 1)}
        data-testid="sticker-load-error"
      />
    );
  }

  // The printed QR always opens the English storefront: bem/nya/fr/zh storefront copy is not reviewed yet.
  const storefrontUrl = getVendorStorefrontUrl(STICKER_LOCALE, profile.slug);
  const qrValue = storefrontUrl ? buildStickerUrl(storefrontUrl) : null;
  const address = storefrontUrl ? displayStickerAddress(storefrontUrl) : null;

  if (!canPrintSticker(profile) || !qrValue || !address) {
    return (
      <VendorEmptyState
        illustration="no-products"
        title={t("sticker.notReady.title")}
        body={t("sticker.notReady.body")}
        data-testid="sticker-not-ready"
      />
    );
  }

  return (
    <div className="space-y-4">
      <style>{printCss(size)}</style>
      <header className="space-y-1 print:hidden">
        <h1 className="font-display text-xl font-semibold text-text">{t("sticker.title")}</h1>
        <p className="text-sm text-text-2">{t("sticker.intro")}</p>
      </header>

      <div className="space-y-3 print:hidden">
        <fieldset className="space-y-2">
          <legend className="text-sm font-semibold text-text">{t("sticker.size.label")}</legend>
          <div className="flex flex-wrap gap-2">
            {STICKER_SIZES.map((option) => (
              <button
                key={option}
                type="button"
                aria-pressed={size === option}
                onClick={() => setSize(option)}
                data-testid={`sticker-size-${option}`}
                className={`min-h-11 rounded-xl border px-4 text-sm font-medium ${
                  size === option
                    ? "border-primary bg-primary text-[var(--primary-btn-fg)]"
                    : "border-border bg-surface text-text"
                }`}
              >
                {t(option === "a5" ? "sticker.size.a5" : "sticker.size.a6")}
              </button>
            ))}
          </div>
        </fieldset>
        <Button
          type="button"
          loadingLabel={t("sticker.actions.print")}
          onClick={() => window.print()}
          data-testid="sticker-print"
        >
          {t("sticker.actions.print")}
        </Button>
        <p className="text-xs text-text-3">{t("sticker.tips")}</p>
      </div>

      <div className="overflow-x-auto print:overflow-visible">
        <StickerSheet
          size={size}
          shopName={profile.display_name}
          qrValue={qrValue}
          labels={{
            sheet: t("sticker.sheet.label"),
            brand: t("sticker.sheet.brand"),
            scan: t("sticker.sheet.scan"),
            qrTitle: t("sticker.sheet.qrTitle", { shop: profile.display_name }),
            visit: t("sticker.sheet.visit", { address }),
          }}
        />
      </div>
    </div>
  );
}
