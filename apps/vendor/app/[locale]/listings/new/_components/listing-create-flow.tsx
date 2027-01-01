"use client";

import { useSession } from "@vergeo/auth/use-session";
import { notify } from "@vergeo/ui/src/toast";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { VendorErrorState } from "../../../_components/async-state";
import { canUseWholesaleCapabilities, isAuditableApproved } from "../../../_lib/kyc-integrity";
import { vendorErrorMessageKey } from "../../../_lib/vendor-errors";
import { createKycClient } from "../../../onboarding/_lib/kyc-client";
import { ListingTipsPanel } from "../../_components/listing-guide";
import { PlanUsageCard } from "../../_components/plan-usage-card";
import { useCanPickListingProductClass } from "../../_lib/listing-class-admin";
import { createAiMediaClient } from "../_lib/ai-media-client";
import {
  buildListingFieldLabels,
  FIELD_ERRORS_KEY,
  readFieldErrorMessages,
} from "../_lib/field-labels";
import { createListingClient } from "../_lib/listing-client";
import { Spinner, Switch, Tabs } from "../_lib/ui";

import { AttachForm } from "./attach-form";
import { CanonicalSearch } from "./canonical-search";
import { NewCanonicalForm } from "./new-canonical-form";
import {
  clearDraft,
  draftKey,
  ProductDraftProvider,
  useDraftField,
  useProductDraft,
} from "./product-draft";
import { QuickListForm } from "./quick-list-form";

import type { KycApplication } from "../../../onboarding/_lib/types";
import type { ListingCreateResponse } from "../_lib/types";

type ListingCreateFlowProps = {
  locale: string;
};

type FlowTab = "attach" | "new_canonical" | "quick_list";

export function ListingCreateFlow({ locale }: ListingCreateFlowProps) {
  const { session, loading: sessionLoading } = useSession();
  const lastKey = useRef<string | null>(null);
  useEffect(() => {
    if (!sessionLoading && !session) {
      clearDraft(lastKey.current);
      lastKey.current = null;
    }
  }, [sessionLoading, session]);
  return (
    <AccountFlow
      key={session?.user?.id}
      locale={locale}
      session={session}
      sessionLoading={sessionLoading}
      lastKey={lastKey}
    />
  );
}

function AccountFlow({
  locale,
  session,
  sessionLoading,
  lastKey,
}: ListingCreateFlowProps & {
  session: ReturnType<typeof useSession>["session"];
  sessionLoading: boolean;
  lastKey: { current: string | null };
}) {
  const t = useTranslations("vendor");
  const tCommon = useTranslations("common");
  const router = useRouter();
  const [kycApp, setKycApp] = useState<KycApplication | null>(null);
  const [loadingTier, setLoadingTier] = useState(true);
  const [kycErrorKey, setKycErrorKey] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const getToken = useCallback(() => session?.access_token ?? null, [session?.access_token]);
  const kycClient = useMemo(() => createKycClient(getToken), [getToken]);

  const storageKey = draftKey(session?.user?.id, kycApp?.vendor_id);
  useEffect(() => {
    if (storageKey) lastKey.current = storageKey;
  }, [lastKey, storageKey]);

  const signedIn = Boolean(session);
  useEffect(() => {
    if (sessionLoading) {
      return;
    }
    if (!signedIn) {
      setLoadingTier(false);
      return;
    }
    let cancelled = false;
    setLoadingTier(true);
    setKycErrorKey(null);
    void kycClient
      .getApplication()
      .then((app: KycApplication) => {
        if (!cancelled) {
          setKycApp(app);
        }
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setKycApp(null);
          setKycErrorKey(vendorErrorMessageKey(caught, "listings"));
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoadingTier(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [kycClient, reloadKey, signedIn, sessionLoading]);

  if (sessionLoading || loadingTier) {
    return (
      <div className="flex min-h-[50dvh] items-center justify-center">
        <Spinner label={t("listings.loading")} />
      </div>
    );
  }

  if (!session) {
    router.replace(`/${locale}/login`);
    return (
      <div
        className="flex min-h-[50dvh] flex-col items-center justify-center gap-3 px-4 text-center"
        role="status"
        data-testid="listing-create-sign-in-redirect"
      >
        <p className="text-sm text-text-2">{t("listings.new.signInRedirect")}</p>
        <Spinner label={t("listings.new.signInRedirect")} />
      </div>
    );
  }

  if (kycErrorKey) {
    return (
      <VendorErrorState
        title={t(kycErrorKey as "listings.errors.permissionDenied")}
        body={t("listings.errors.retryHint")}
        retryLabel={tCommon("common.retry")}
        onRetry={() => setReloadKey((value) => value + 1)}
      />
    );
  }

  return (
    <ProductDraftProvider key={storageKey} storageKey={storageKey}>
      <ProductForms locale={locale} session={session} kycApp={kycApp} />
    </ProductDraftProvider>
  );
}

function ProductForms({
  locale,
  session,
  kycApp,
}: ListingCreateFlowProps & {
  session: NonNullable<ReturnType<typeof useSession>["session"]>;
  kycApp: KycApplication | null;
}) {
  const { draft, update, clear } = useProductDraft();
  const showProductClassSelect = useCanPickListingProductClass(session);
  const activeTab = draft.tab === "quick_list" && !showProductClassSelect ? "attach" : draft.tab;
  const setActiveTab = (tab: FlowTab) => update((prev) => ({ ...prev, tab }));
  const [productId, setProductId] = useDraftField("productId", "");
  const changeProduct = () => update(({ attachFields: _fields, productId: _id, ...rest }) => rest);
  const t = useTranslations("vendor");
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  // Colour/size options are set on the edit screen (variant photos need the
  // listing's uploaded images), so opting in routes there after creation.
  const [wantsOptions, setWantsOptions] = useDraftField("wantsOptions", false);

  const getToken = useCallback(() => session?.access_token ?? null, [session?.access_token]);
  const listingClient = useMemo(() => createListingClient(getToken), [getToken]);
  const aiMediaClient = useMemo(() => createAiMediaClient(getToken), [getToken]);

  const wholesaleEnabled = kycApp
    ? canUseWholesaleCapabilities({
        kyc_tier: kycApp.kyc_tier,
        kyc_status: kycApp.kyc_status,
        kyc_record_id: kycApp.kyc_record_id,
        kyc_record_status: kycApp.kyc_record_status,
      })
    : false;

  const kycApproved = kycApp
    ? isAuditableApproved({
        kyc_tier: kycApp.kyc_tier,
        kyc_status: kycApp.kyc_status,
        kyc_record_id: kycApp.kyc_record_id,
        kyc_record_status: kycApp.kyc_record_status,
      })
    : false;

  const fieldLabels = useMemo(
    () => buildListingFieldLabels(t as unknown as (key: string) => string),
    [t],
  );

  const fieldErrorMessages = useMemo(() => readFieldErrorMessages(t.raw(FIELD_ERRORS_KEY)), [t]);

  const submitFailureLabels = useMemo(
    () => ({
      network: t("submitErrors.network"),
      serverFallback: t("submitErrors.serverFallback"),
      submitError: t("submitErrors.serverFallback"),
      translateVendorKey: (key: string) => (t.has(key) ? t(key) : undefined),
    }),
    [t],
  );

  // Real reasons for refusals that used to read "check your internet".
  const errorsByCode = useMemo(
    () => ({
      prohibited_listing: t("listings.errors.prohibitedListing"),
      category_unavailable: t("listings.errors.categoryUnavailable"),
      product_not_attachable: t("listings.errors.product_not_active"),
      product_not_found: t("listings.errors.product_not_found"),
      category_not_found: t("listings.errors.category_not_found"),
    }),
    [t],
  );

  const commissionLabels = useMemo(
    () => ({
      heading: t("listings.commission.heading"),
      body: t("listings.commission.body"),
      rate: String(t.raw("listings.commission.rate")),
    }),
    [t],
  );

  const handleSuccess = (
    response: ListingCreateResponse,
    mode: FlowTab,
    requiresEvidence: boolean,
  ) => {
    clear();
    const message = requiresEvidence
      ? t("listings.success.evidence")
      : mode === "new_canonical"
        ? t("listings.success.moderation")
        : response.status === "draft"
          ? t("listings.success.draft")
          : t("listings.success.live");
    setSuccessMessage(message);
    // The toast outlives the redirect to the listings page.
    notify.success(message);
    setError(null);
    window.setTimeout(() => {
      router.push(`/${locale}/listings/${response.listing_id}/edit#photos`);
    }, 1200);
  };

  const allTabs = [
    {
      key: "attach",
      label: t("listings.tabs.attach"),
      panel: (
        <div className="flex flex-col gap-4">
          {!productId ? (
            <CanonicalSearch
              client={listingClient}
              selectedId={null}
              onSelect={(item) => setProductId(item.entity_id)}
              labels={{
                placeholder: t("listings.attach.searchPlaceholder"),
                searching: t("listings.attach.searching"),
                empty: t("listings.attach.empty"),
                failed: t("listings.errors.searchFailed"),
                hint: t("listings.attach.hint"),
              }}
            />
          ) : (
            <>
              <button
                type="button"
                className="min-h-11 self-start text-sm text-primary"
                onClick={() => changeProduct()}
              >
                {t("listings.attach.changeProduct")}
              </button>
              <AttachForm
                client={listingClient}
                productId={productId}
                wholesaleEnabled={wholesaleEnabled}
                showProductClassSelect={showProductClassSelect}
                onSuccess={(response, requiresEvidence) =>
                  handleSuccess(response, "attach", requiresEvidence)
                }
                onError={setError}
                labels={{
                  specHeading: t("listings.attach.specHeading"),
                  publish: t("listings.attach.publish"),
                  publishing: t("listings.attach.publishing"),
                  fields: fieldLabels,
                  commission: commissionLabels,
                  ...submitFailureLabels,
                  standaloneRequired: t("listings.errors.standalone_required"),
                  draftInvalid: t("listings.errors.draftInvalid"),
                  publishBlocked: t("listings.errors.publishBlocked"),
                  fieldErrors: fieldErrorMessages,
                  listingLimit: t("plans.limitReachedShort"),
                  errorsByCode,
                }}
              />
            </>
          )}
        </div>
      ),
    },
    {
      key: "new_canonical",
      label: t("listings.tabs.newCanonical"),
      panel: (
        <NewCanonicalForm
          client={listingClient}
          photoDraftClient={aiMediaClient}
          wholesaleEnabled={wholesaleEnabled}
          showProductClassSelect={showProductClassSelect}
          onSuccess={(response, requiresEvidence) =>
            handleSuccess(response, "new_canonical", requiresEvidence)
          }
          onError={setError}
          labels={{
            details: {
              about: t("listings.newCanonical.details.about"),
              heading: t("listings.newCanonical.details.heading"),
              help: t("listings.newCanonical.details.help"),
              name: t("listings.newCanonical.details.name"),
              value: t("listings.newCanonical.details.value"),
              add: t("listings.newCanonical.details.add"),
              remove: t("listings.newCanonical.details.remove"),
              invalid: t("listings.newCanonical.details.invalid"),
            },
            heading: t("listings.newCanonical.heading"),
            intro: t("listings.newCanonical.intro"),
            nameLabel: t("listings.newCanonical.nameLabel"),
            namePlaceholder: t("listings.newCanonical.namePlaceholder"),
            brandLabel: t("listings.newCanonical.brandLabel"),
            brandPlaceholder: t("listings.newCanonical.brandPlaceholder"),
            categoryLabel: t("listings.newCanonical.categoryLabel"),
            categoryPlaceholder: t("listings.newCanonical.categoryPlaceholder"),
            submit: t("listings.newCanonical.submit"),
            submitting: t("listings.newCanonical.submitting"),
            moderationNotice: t("listings.newCanonical.moderationNotice"),
            electronicsSpec: {
              heading: t("listings.electronicsSpec.heading"),
              help: t("listings.electronicsSpec.help"),
              warranty: t("listings.electronicsSpec.warranty"),
              warrantyPlaceholder: t("listings.electronicsSpec.warrantyPlaceholder"),
              wattage: t("listings.electronicsSpec.wattage"),
              wattagePlaceholder: t("listings.electronicsSpec.wattagePlaceholder"),
              capacity: t("listings.electronicsSpec.capacity"),
              capacityPlaceholder: t("listings.electronicsSpec.capacityPlaceholder"),
              model: t("listings.electronicsSpec.model"),
              modelPlaceholder: t("listings.electronicsSpec.modelPlaceholder"),
              installationAvailable: t("listings.electronicsSpec.installationAvailable"),
              installationUnset: t("listings.electronicsSpec.installationUnset"),
              installationYes: t("listings.electronicsSpec.installationYes"),
              installationNo: t("listings.electronicsSpec.installationNo"),
              extraDetailsHeading: t("listings.electronicsSpec.extraDetailsHeading"),
            },
            fields: fieldLabels,
            commission: commissionLabels,
            ...submitFailureLabels,
            standaloneRequired: t("listings.errors.standalone_required"),
            draftInvalid: t("listings.errors.draftInvalid"),
            fieldErrors: fieldErrorMessages,
            listingLimit: t("plans.limitReachedShort"),
            errorsByCode,
            required: t("listings.errors.required"),
            photoDraft: {
              button: t("listings.newCanonical.photoDraft.button"),
              disclosure: t("listings.newCanonical.photoDraft.disclosure"),
              working: t("listings.newCanonical.photoDraft.working"),
              failed: t("listings.newCanonical.photoDraft.failed"),
              proposalHeading: t("listings.newCanonical.photoDraft.proposalHeading"),
              categoryHint: String(t.raw("listings.newCanonical.photoDraft.categoryHint")),
              use: t("listings.newCanonical.photoDraft.use"),
              dismiss: t("listings.newCanonical.photoDraft.dismiss"),
              descriptionButton: t("listings.newCanonical.photoDraft.descriptionButton"),
              descriptionHeading: t("listings.newCanonical.photoDraft.descriptionHeading"),
              descriptionUse: t("listings.newCanonical.photoDraft.descriptionUse"),
            },
          }}
        />
      ),
    },
    {
      key: "quick_list",
      label: t("listings.tabs.quickList"),
      panel: (
        <QuickListForm
          client={listingClient}
          wholesaleEnabled={wholesaleEnabled}
          showProductClassSelect={showProductClassSelect}
          onSuccess={(response, requiresEvidence) =>
            handleSuccess(response, "quick_list", requiresEvidence)
          }
          onError={setError}
          onRequestCatalog={() => {
            setActiveTab("attach");
            changeProduct();
            setError(null);
          }}
          labels={{
            heading: t("listings.quickList.heading"),
            intro: t("listings.quickList.intro"),
            titleLabel: t("listings.quickList.titleLabel"),
            titlePlaceholder: t("listings.quickList.titlePlaceholder"),
            categoryLabel: t("listings.newCanonical.categoryLabel"),
            categoryPlaceholder: t("listings.newCanonical.categoryPlaceholder"),
            descriptionLabel: t("listings.quickList.descriptionLabel"),
            descriptionHelp: t("listings.quickList.descriptionHelp"),
            descriptionInvalid: t("listings.quickList.descriptionInvalid"),
            saveDraft: t("listings.quickList.saveDraft"),
            savingDraft: t("listings.quickList.savingDraft"),
            draftNotice: t("listings.quickList.draftNotice"),
            canonicalRequired: t("listings.quickList.canonicalRequired"),
            catalogLabel: t("listings.tabs.attach"),
            categoriesUnavailable: t("listings.quickList.categoriesUnavailable"),
            fields: fieldLabels,
            ...submitFailureLabels,
            standaloneRequired: t("listings.errors.standalone_required"),
            policyBlocked: t("listings.errors.policyBlocked"),
            draftInvalid: t("listings.errors.draftInvalid"),
            fieldErrors: fieldErrorMessages,
            listingLimit: t("plans.limitReachedShort"),
            errorsByCode,
            required: t("listings.errors.required"),
            moreDetails: t("listings.quickList.moreDetails"),
          }}
        />
      ),
    },
  ];
  // One-off items are closed for shops during the pilot (King, 6 Dec): only admins who can
  // pick a product class see the tab, so nobody sees a form that cannot be used.
  const tabs = allTabs.filter(
    (tab) => tab.key !== "quick_list" || showProductClassSelect || activeTab === "quick_list",
  );

  return (
    <div className="flex flex-col gap-4">
      <header className="space-y-1">
        <h1 className="font-display text-h3 text-display-ink">{t("listings.title")}</h1>
        <p className="text-sm text-text-2">{t("listings.intro")}</p>
      </header>

      <PlanUsageCard locale={locale} />

      <ListingTipsPanel defaultOpen />

      {!kycApproved ? (
        <div
          className="rounded-lg border border-warning/30 bg-warning/10 p-3 text-sm text-text"
          role="status"
        >
          <p className="font-medium">{t("listings.kycGate.title")}</p>
          <p className="mt-1">{t("listings.kycGate.body")}</p>
          <Link
            className="mt-2 inline-flex min-h-11 items-center font-medium text-primary underline"
            href={`/${locale}/onboarding/status`}
          >
            {t("listings.kycGate.cta")}
          </Link>
        </div>
      ) : null}

      {!wholesaleEnabled && kycApproved ? (
        <p className="text-xs text-text-2" role="note">
          {t("listings.kycGate.wholesaleLocked")}
        </p>
      ) : null}

      {error ? (
        <p
          role="alert"
          className="rounded-lg border border-danger/30 bg-danger/5 p-3 text-sm text-danger"
        >
          {error}
        </p>
      ) : null}
      {successMessage ? (
        <p
          role="status"
          className="rounded-lg border border-success/30 bg-success/5 p-3 text-sm text-success"
        >
          {successMessage}
        </p>
      ) : null}

      <Switch
        label={t("listings.variants.createOptIn")}
        checked={wantsOptions}
        data-testid="listing-create-wants-options"
        onChange={(event) => setWantsOptions(event.target.checked)}
      />

      {/* After a product is created the page moves on in a moment: lock everything so a
          second press cannot create a second product. */}
      <fieldset disabled={Boolean(successMessage)} className="contents min-w-0 border-0 p-0 m-0">
        <Tabs
          ariaLabel={t("listings.tabs.ariaLabel")}
          items={tabs}
          value={activeTab}
          onValueChange={(key) => {
            setActiveTab(key as FlowTab);
            setError(null);
          }}
        />
      </fieldset>
    </div>
  );
}
