"use client";

import { useSession } from "@vergeo/auth/use-session";
import { ApiError } from "@vergeo/config";
import { notify } from "@vergeo/ui/src/toast";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { getVendorStorefrontUrl } from "../../../../lib/customer-app";
import { VendorEmptyState, VendorErrorState } from "../../_components/async-state";
import { buildLocationPayload } from "../../_components/location-picker/build-location-payload";
import { LocationPicker } from "../../_components/location-picker/location-picker";
import { VendorPageSkeleton } from "../../_components/page-skeleton";
import { VendorFormLayout } from "../../_components/vendor-page";
import { shouldShowPreferredBadge } from "../../_lib/kyc-integrity";
import { vendorErrorMessageKey, vendorProfileLoadOutcome } from "../../_lib/vendor-errors";
import { Button, FormField, Input, Switch, Textarea } from "../../listings/new/_lib/ui";
import { createProfileClient } from "../_lib/profile-client";

import { BrandThemeEditor } from "./brand-theme-editor";
import { CompletenessMeter } from "./completeness-meter";
import { CoverUpload } from "./cover-upload";
import { HoursEditor } from "./hours-editor";
import { LogoUpload } from "./logo-upload";
import { SlugField } from "./slug-field";
import { TpinFieldCard } from "./tpin-field-card";

import type { ProfilePatchPayload, VendorProfile } from "../_lib/profile-client";
import type { BrandTheme } from "@vergeo/ui/src/brand-theme";

const DEFAULT_HOURS = {
  mon: { open: "08:00", close: "17:00", closed: false },
  tue: { open: "08:00", close: "17:00", closed: false },
  wed: { open: "08:00", close: "17:00", closed: false },
  thu: { open: "08:00", close: "17:00", closed: false },
  fri: { open: "08:00", close: "17:00", closed: false },
  sat: { open: "09:00", close: "13:00", closed: false },
  sun: { open: "09:00", close: "13:00", closed: true },
};

type ProfileEditorProps = {
  /** Flag `shop_sticker_qr` (resolved server-side); false hides the sticker link. */
  showSticker?: boolean;
};

export function ProfileEditor({ showSticker = false }: ProfileEditorProps = {}) {
  const t = useTranslations("vendor");
  const tCommon = useTranslations("common");
  const params = useParams<{ locale: string }>();
  const locale = params.locale ?? "en";
  const { session, loading: sessionLoading } = useSession();
  const [profile, setProfile] = useState<VendorProfile | null>(null);
  const [displayName, setDisplayName] = useState("");
  const [description, setDescription] = useState("");
  const [whatsapp, setWhatsapp] = useState("");
  const [slug, setSlug] = useState("");
  const [logoUrl, setLogoUrl] = useState<string | null>(null);
  const [coverUrl, setCoverUrl] = useState<string | null>(null);
  const [brandTheme, setBrandTheme] = useState<BrandTheme>({
    primary: null,
    accent: null,
  });
  const [hours, setHours] = useState<VendorProfile["hours"]>(DEFAULT_HOURS);
  const [lat, setLat] = useState("");
  const [lng, setLng] = useState("");
  const [landmark, setLandmark] = useState("");
  const [landmarkError, setLandmarkError] = useState<string | null>(null);
  const [displayNameError, setDisplayNameError] = useState<string | null>(null);
  const [fetching, setFetching] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loadErrorKey, setLoadErrorKey] = useState<string | null>(null);
  const [loadOutcome, setLoadOutcome] = useState<"no_shop" | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const hasSession = Boolean(session?.access_token);
  // Read the token through a ref so a silent token refresh does not rebuild the
  // client and re-run the load (which would flash the skeleton and drop edits).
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
        if (cancelled) {
          return;
        }
        setProfile(loaded);
        setDisplayName(loaded.display_name);
        setDescription(loaded.description ?? "");
        setWhatsapp(loaded.whatsapp_msisdn ?? "");
        setSlug(loaded.slug);
        setLogoUrl(loaded.logo_url);
        setCoverUrl(loaded.cover_url);
        setBrandTheme(loaded.brand_theme ?? { primary: null, accent: null });
        setHours(Object.keys(loaded.hours).length > 0 ? loaded.hours : DEFAULT_HOURS);
        setLat(loaded.lat?.toString() ?? "");
        setLng(loaded.lng?.toString() ?? "");
        setLandmark(loaded.landmark ?? "");
      })
      .catch((caught: unknown) => {
        if (cancelled) {
          return;
        }
        setProfile(null);
        const outcome = vendorProfileLoadOutcome(caught);
        if (outcome === "no_shop") {
          setLoadOutcome("no_shop");
          setLoadErrorKey(null);
        } else if (outcome === "auth") {
          setLoadOutcome(null);
          setLoadErrorKey("profile.errors.authRequired");
        } else {
          setLoadOutcome(null);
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
  }, [profileClient, reloadKey, hasSession, sessionLoading]);

  const handleSave = async () => {
    setSaving(true);
    setError(null);
    setLandmarkError(null);
    setDisplayNameError(null);
    setSuccess(null);

    const trimmedName = displayName.trim();
    if (!trimmedName) {
      setDisplayNameError(t("profile.errors.displayNameRequired"));
      setSaving(false);
      return;
    }

    const payload: ProfilePatchPayload = {
      display_name: trimmedName,
      description: description.trim(),
      whatsapp_msisdn: whatsapp.trim(),
      logo_url: logoUrl ?? undefined,
      // Empty string (not undefined) so the remove button can clear the cover.
      cover_url: coverUrl ?? "",
      brand_theme: brandTheme,
      hours,
    };

    if (!profile?.slug_locked && slug.trim() && slug.trim() !== profile?.slug) {
      payload.slug = slug.trim();
    }

    const locationPayload = buildLocationPayload(profile, { lat, lng, landmark });
    if (locationPayload) {
      payload.location = locationPayload;
    }

    try {
      const updated = await profileClient.updateProfile(payload);
      setProfile(updated);
      setSlug(updated.slug);
      setWhatsapp(updated.whatsapp_msisdn ?? "");
      setCoverUrl(updated.cover_url);
      setSuccess(t("profile.success.saved"));
      notify.success(t("profile.success.saved"));
    } catch (caught) {
      if (caught instanceof ApiError) {
        const messageKey = caught.details.message_key;
        if (typeof messageKey === "string" && messageKey.startsWith("vendor.profile.errors.")) {
          const key = messageKey.replace("vendor.profile.errors.", "");
          const message = t(`profile.errors.${key}` as "profile.errors.saveFailed");
          if (key === "location_required") {
            setLandmarkError(message);
          } else {
            setError(message);
          }
        } else if (caught.code === "conflict") {
          setError(t("profile.errors.slug_locked"));
        } else {
          setError(t("profile.errors.saveFailed"));
        }
      } else {
        setError(t("profile.errors.saveFailed"));
      }
    } finally {
      setSaving(false);
    }
  };

  if (sessionLoading || fetching) {
    return <VendorPageSkeleton rows={4} label={t("profile.loading")} />;
  }

  if (!hasSession) {
    return (
      <VendorErrorState
        title={t("profile.errors.authRequired")}
        action={
          <Link
            className="press-scale inline-flex min-h-11 items-center justify-center rounded-xl bg-primary px-4 text-sm font-semibold text-[var(--primary-btn-fg)]"
            href={`/${locale}/login`}
            data-testid="profile-sign-in"
          >
            {t("profile.actions.signIn")}
          </Link>
        }
        retryLabel={tCommon("common.retry")}
      />
    );
  }

  if (loadOutcome === "no_shop") {
    return (
      <VendorEmptyState
        illustration="welcome-shop"
        title={t("profile.empty.noShop.title")}
        body={t("profile.empty.noShop.body")}
        action={
          <Link
            className="press-scale inline-flex min-h-11 items-center justify-center rounded-xl bg-primary px-4 text-sm font-semibold text-[var(--primary-btn-fg)]"
            href={`/${locale}/onboarding/status`}
          >
            {t("profile.empty.noShop.cta")}
          </Link>
        }
        data-testid="profile-no-shop"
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
        data-testid="profile-load-error"
      />
    );
  }

  const completeness = profile.completeness ?? {
    logo: false,
    description: false,
    hours: false,
    location: false,
    badge: false,
  };

  // Preferred badge only from API boolean — never invent from kyc_tier (VEND-01).
  const showPreferred = shouldShowPreferredBadge(profile.preferred_badge);
  const storefrontUrl = getVendorStorefrontUrl(locale, profile.slug);
  const isPartialShop = profile.completeness_score < 100;

  return (
    <div className="space-y-4">
      {isPartialShop ? (
        <VendorEmptyState
          illustration="no-products"
          title={t("profile.empty.partial.title")}
          body={t("profile.empty.partial.body")}
          data-testid="profile-partial-shop"
        />
      ) : null}
      <header className="space-y-1">
        <h1 className="font-display text-xl font-semibold text-text">{t("profile.title")}</h1>
        <p className="text-sm text-text-2">{t("profile.intro")}</p>
        {storefrontUrl ? (
          <a
            href={storefrontUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex min-h-11 items-center text-sm font-medium text-primary underline-offset-2 hover:underline"
          >
            {t("profile.actions.viewStorefront")}
          </a>
        ) : (
          <p className="text-xs text-text-3">{t("profile.actions.viewStorefrontUnavailable")}</p>
        )}
        {showSticker && storefrontUrl && profile.status === "active" ? (
          <Link
            href={`/${locale}/sticker`}
            data-testid="profile-print-sticker"
            className="inline-flex min-h-11 items-center text-sm font-medium text-primary underline-offset-2 hover:underline"
          >
            {t("profile.actions.printSticker")}
          </Link>
        ) : null}
      </header>

      <VendorFormLayout
        aside={
          <div className="rounded-xl border border-border bg-surface p-4 shadow-1">
            <CompletenessMeter score={profile.completeness_score} breakdown={completeness} />
          </div>
        }
        main={
          <form
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault();
              void handleSave();
            }}
          >
            <section className="space-y-2">
              <h2 className="text-sm font-semibold text-text">{t("profile.sections.basics")}</h2>
              <FormField
                label={t("profile.fields.displayNameLabel")}
                errorMessage={displayNameError ?? undefined}
              >
                <Input
                  value={displayName}
                  onChange={(event) => {
                    setDisplayName(event.target.value);
                    if (event.target.value.trim()) {
                      setDisplayNameError(null);
                    }
                  }}
                  disabled={saving}
                  aria-invalid={displayNameError ? true : undefined}
                />
              </FormField>
              <SlugField
                slug={slug}
                slugLocked={profile.slug_locked}
                previousSlug={profile.previous_slug ?? null}
                disabled={saving}
                onChange={setSlug}
              />
              <FormField label={t("profile.fields.descriptionLabel")}>
                <Textarea
                  value={description}
                  onChange={(event) => setDescription(event.target.value)}
                  disabled={saving}
                  rows={4}
                  size="sm"
                  placeholder={t("profile.fields.descriptionPlaceholder")}
                />
              </FormField>
              <p className="text-xs text-text-3">{t("profile.fields.descriptionHelp")}</p>
            </section>

            {process.env.NEXT_PUBLIC_VENDOR_TAX_IDS_ENABLED === "true" ? <TpinFieldCard /> : null}

            <section className="space-y-2">
              <h2 className="text-sm font-semibold text-text">{t("profile.sections.contact")}</h2>
              <FormField label={t("profile.fields.whatsappLabel")}>
                <Input
                  type="tel"
                  inputMode="tel"
                  value={whatsapp}
                  onChange={(event) => setWhatsapp(event.target.value)}
                  disabled={saving}
                  placeholder={t("profile.fields.whatsappPlaceholder")}
                />
              </FormField>
              <p className="text-xs text-text-3">{t("profile.fields.whatsappHelp")}</p>
            </section>

            <section className="space-y-2">
              <h2 className="text-sm font-semibold text-text">{t("profile.sections.cover")}</h2>
              <CoverUpload
                coverUrl={coverUrl}
                disabled={saving}
                getToken={getToken}
                onUploaded={setCoverUrl}
                onRemove={() => setCoverUrl(null)}
              />
            </section>

            <section className="space-y-2">
              <h2 className="text-sm font-semibold text-text">{t("profile.sections.logo")}</h2>
              <LogoUpload
                logoUrl={logoUrl}
                shopName={displayName}
                disabled={saving}
                getToken={getToken}
                onUploaded={setLogoUrl}
              />
            </section>

            <section className="space-y-2">
              <h2 className="text-sm font-semibold text-text">{t("profile.brand.title")}</h2>
              <BrandThemeEditor
                value={brandTheme}
                onChange={setBrandTheme}
                logoUrl={logoUrl}
                disabled={saving}
              />
            </section>

            <section className="space-y-2">
              <h2 className="text-sm font-semibold text-text">{t("profile.sections.location")}</h2>
              <LocationPicker
                value={{ lat, lng, landmark }}
                onChange={(next) => {
                  setLat(next.lat);
                  setLng(next.lng);
                  setLandmark(next.landmark);
                  if (next.landmark.trim()) {
                    setLandmarkError(null);
                  }
                }}
                getToken={getToken}
                disabled={saving}
                landmarkError={landmarkError}
              />
            </section>

            <section>
              <HoursEditor hours={hours} disabled={saving} onChange={setHours} />
            </section>

            {showPreferred ? (
              <div className="rounded-lg border border-success/30 bg-success/10 p-3 text-sm text-success">
                <Switch checked disabled label={t("profile.badge.preferred")} />
              </div>
            ) : (
              <p className="text-sm text-text-2">{t("profile.badge.hint")}</p>
            )}

            {error ? (
              <p className="text-sm text-danger" role="alert">
                {error}
              </p>
            ) : null}
            {success ? (
              <p className="text-sm text-success" role="status">
                {success}
              </p>
            ) : null}

            <Button
              type="submit"
              disabled={saving}
              loading={saving}
              loadingLabel={t("profile.actions.saving")}
              className="min-h-11 w-full"
            >
              {t("profile.actions.save")}
            </Button>
          </form>
        }
      />
    </div>
  );
}
