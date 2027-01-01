"use client";

import {
  EMPTY_ELECTRONICS_SPEC,
  electronicsSpecToRecord,
  isElectronicsCategory,
  isReservedElectronicsSpecKey,
  mergeElectronicsAndFreeformSpec,
} from "@vergeo/config";
import { CategorySelection, categoryPath } from "@vergeo/ui/src/category-selection";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";

import { describeListingError } from "../_lib/listing-errors";
import {
  NEW_CANONICAL_FIELD_FOCUS_ORDER,
  listingFieldDomId,
  scheduleFocusFirstListingFieldError,
} from "../_lib/listing-form-focus";
import { Button, FormField, Input, Spinner } from "../_lib/ui";

import { buildCanonicalSpec } from "./canonical-details";
import { CanonicalDetailsFields, type CanonicalDetailsLabels } from "./canonical-details-fields";
import { CommissionBanner } from "./commission-banner";
import { ElectronicsSpecFields, type ElectronicsSpecLabels } from "./electronics-spec-fields";
import {
  DEFAULT_LISTING_FIELDS,
  ListingFields,
  listingFieldErrors,
  parseListingFieldValues,
  requiresListingEvidence,
} from "./listing-fields";
import { PhotoDraftPanel, type PhotoDraftClient, type PhotoDraftLabels } from "./photo-draft-panel";
import { useDraftField } from "./product-draft";

import type { createListingClient } from "../_lib/listing-client";
import type { CategoryOption, ListingCreateResponse } from "../_lib/types";

type ListingClient = ReturnType<typeof createListingClient>;

type NewCanonicalFormProps = {
  client: ListingClient;
  /** Present only where the AI photo draft can be offered (flag-gated server side). */
  photoDraftClient?: PhotoDraftClient;
  wholesaleEnabled: boolean;
  showProductClassSelect: boolean;
  onSuccess: (response: ListingCreateResponse, requiresEvidence: boolean) => void;
  onError: (message: string) => void;
  labels: {
    details: CanonicalDetailsLabels;
    heading: string;
    intro: string;
    nameLabel: string;
    namePlaceholder: string;
    brandLabel: string;
    brandPlaceholder: string;
    categoryLabel: string;
    categoryPlaceholder: string;
    submit: string;
    submitting: string;
    moderationNotice: string;
    fields: Parameters<typeof ListingFields>[0]["labels"];
    commission: Parameters<typeof CommissionBanner>[0]["labels"];
    submitError: string;
    network?: string;
    serverFallback?: string;
    standaloneRequired: string;
    draftInvalid?: string;
    fieldErrors?: Record<string, string>;
    /** Listing cap reached (plan or KYC) — friendly upgrade copy. */
    listingLimit?: string;
    /** Server reasons with their own wording (banned item, closed category, …). */
    errorsByCode?: Record<string, string>;
    translateVendorKey?: (keyWithoutPrefix: string) => string | undefined;
    required: string;
    photoDraft?: PhotoDraftLabels;
    electronicsSpec?: ElectronicsSpecLabels;
  };
};

export function NewCanonicalForm({
  client,
  photoDraftClient,
  wholesaleEnabled,
  showProductClassSelect,
  onSuccess,
  onError,
  labels,
}: NewCanonicalFormProps) {
  const taxonomyText = useTranslations("common.categorySelection");
  const [categories, setCategories] = useState<CategoryOption[]>([]);
  const [loadingCategories, setLoadingCategories] = useState(true);
  const [productName, setProductName] = useDraftField("productName", "");
  const [description, setDescription] = useDraftField("description", "");
  const [details, setDetails] = useDraftField("details", []);
  const [electronicsSpec, setElectronicsSpec] = useDraftField(
    "electronicsSpec",
    EMPTY_ELECTRONICS_SPEC,
  );
  const [brand, setBrand] = useDraftField("brand", "");
  const [categoryId, setCategoryId] = useDraftField("categoryId", "");
  const [fields, setFields] = useDraftField("fields", DEFAULT_LISTING_FIELDS);
  const [submitting, setSubmitting] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});

  useEffect(() => {
    let cancelled = false;
    void client
      .listCategories()
      .then((items) => {
        if (!cancelled) {
          setCategories(items);
        }
      })
      .catch(() => {
        if (!cancelled) {
          onError(labels.submitError);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoadingCategories(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [client, labels.submitError, onError]);

  const selectedCategory = categories.find((item) => item.id === categoryId) ?? null;
  const showElectronicsSpec = isElectronicsCategory(selectedCategory?.commission_key);
  const freeformDetails = useMemo(
    () =>
      showElectronicsSpec
        ? details.filter((entry) => !isReservedElectronicsSpecKey(entry.name))
        : details,
    [details, showElectronicsSpec],
  );

  const handleSubmit = async () => {
    const nextErrors: Record<string, string> = {
      ...listingFieldErrors(fields, labels.fields),
    };
    if (!productName.trim()) nextErrors.product_name = labels.required;
    if (
      !categoryPath(
        categories.map((item) => ({
          id: item.id,
          parentId: item.parent_id ?? null,
          label: item.name,
        })),
        categoryId,
      ).length
    ) {
      nextErrors.category_id = labels.required;
    }
    if (Object.keys(nextErrors).length > 0) {
      setFieldErrors(nextErrors);
      scheduleFocusFirstListingFieldError(nextErrors, NEW_CANONICAL_FIELD_FOCUS_ORDER);
      onError(
        nextErrors.product_name || nextErrors.category_id
          ? labels.required
          : (labels.draftInvalid ?? labels.submitError),
      );
      return;
    }
    setFieldErrors({});

    const freeform = buildCanonicalSpec(freeformDetails);
    const spec =
      freeform !== null && showElectronicsSpec
        ? mergeElectronicsAndFreeformSpec(electronicsSpecToRecord(electronicsSpec), freeform)
        : freeform;
    // The API caps a spec at 32 keys; the electronics fields count towards it.
    if (spec === null || Object.keys(spec).length > 32 || description.length > 5000) {
      onError(labels.details.invalid);
      return;
    }
    setSubmitting(true);
    try {
      const parsed = parseListingFieldValues(fields);
      const response = await client.createListing({
        mode: "new_canonical",
        product_name: productName.trim(),
        brand: brand.trim() || null,
        description: description.trim(),
        spec,
        category_id: categoryId,
        price_ngwee: parsed.priceNgwee,
        product_class: fields.productClass,
        sale_unit: fields.saleUnit,
        unit_step_milli: parsed.unitStepMilli,
        min_steps: parsed.minSteps,
        condition: fields.condition,
        defect_notes: parsed.defectNotes,
        condition_detail: parsed.conditionDetail,
        fulfilment_options: fields.fulfilmentOptions,
        fulfilment_mode: fields.fulfilmentMode,
        lead_time_days: parsed.leadTimeDays,
        vendor_capacity_per_week: parsed.vendorCapacityPerWeek,
        stock_mode: fields.stockMode,
        stock_qty: parsed.stockQty,
        wholesale: fields.wholesale,
        moq: parsed.moq,
        publish: !requiresListingEvidence(fields),
      });
      onSuccess(response, response.requires_evidence ?? requiresListingEvidence(fields));
    } catch (caught: unknown) {
      const result = describeListingError(
        caught,
        {
          standaloneRequired: labels.standaloneRequired,
          draftInvalid: labels.draftInvalid,
          fieldErrors: labels.fieldErrors,
          listingLimit: labels.listingLimit,
          byCode: labels.errorsByCode,
          network: labels.network ?? labels.submitError,
          serverFallback: labels.serverFallback ?? labels.submitError,
          translateVendorKey: labels.translateVendorKey,
        },
        "draft",
      );
      setFieldErrors(result.fields);
      scheduleFocusFirstListingFieldError(result.fields, NEW_CANONICAL_FIELD_FOCUS_ORDER);
      onError([result.message, ...result.unplaced].join(" "));
    } finally {
      setSubmitting(false);
    }
  };

  const categoryErrorId = `${listingFieldDomId("category_id")}-error`;

  if (loadingCategories) {
    return <Spinner label={labels.submitting} />;
  }

  return (
    <div className="flex flex-col gap-4">
      <header className="space-y-1">
        <h2 className="font-display text-h4 text-display-ink">{labels.heading}</h2>
        <p className="text-sm text-text-2">{labels.intro}</p>
      </header>

      {labels.photoDraft && photoDraftClient ? (
        <PhotoDraftPanel
          client={photoDraftClient}
          labels={labels.photoDraft}
          currentName={productName}
          onApply={(draft) => {
            setProductName(draft.name);
            if (draft.brand) setBrand(draft.brand);
            if (draft.details.length > 0) setDetails(draft.details);
          }}
          onApplyDescription={setDescription}
        />
      ) : null}

      <FormField
        id={listingFieldDomId("product_name")}
        label={labels.nameLabel}
        required
        requiredMarker="*"
        errorMessage={fieldErrors.product_name}
      >
        <Input
          value={productName}
          onChange={(event) => setProductName(event.target.value)}
          placeholder={labels.namePlaceholder}
        />
      </FormField>

      <FormField label={labels.brandLabel}>
        <Input
          value={brand}
          onChange={(event) => setBrand(event.target.value)}
          placeholder={labels.brandPlaceholder}
        />
      </FormField>

      <div
        id={listingFieldDomId("category_id")}
        aria-invalid={fieldErrors.category_id ? true : undefined}
        aria-describedby={fieldErrors.category_id ? categoryErrorId : undefined}
      >
        <CategorySelection
          nodes={categories.map((item) => ({
            id: item.id,
            parentId: item.parent_id ?? null,
            label: item.name,
          }))}
          value={categoryId}
          onChange={setCategoryId}
          disabled={loadingCategories || submitting}
          labels={{
            category: labels.categoryLabel,
            subcategory: taxonomyText("subcategory"),
            placeholder: labels.categoryPlaceholder,
            empty: taxonomyText("empty"),
            unavailable: taxonomyText("unavailable"),
          }}
        />

        {fieldErrors.category_id ? (
          <p id={categoryErrorId} role="alert" className="mt-2 text-sm text-danger">
            {fieldErrors.category_id}
          </p>
        ) : null}
      </div>

      {selectedCategory ? (
        <CommissionBanner
          commission={selectedCategory.commission}
          categoryName={selectedCategory.name}
          labels={labels.commission}
        />
      ) : null}

      {showElectronicsSpec && labels.electronicsSpec ? (
        <ElectronicsSpecFields
          values={electronicsSpec}
          onChange={setElectronicsSpec}
          labels={labels.electronicsSpec}
        />
      ) : null}

      <CanonicalDetailsFields
        description={description}
        entries={details}
        onDescription={setDescription}
        onEntries={setDetails}
        labels={
          showElectronicsSpec && labels.electronicsSpec
            ? {
                ...labels.details,
                heading: labels.electronicsSpec.extraDetailsHeading,
                help: labels.details.help,
              }
            : labels.details
        }
      />

      <ListingFields
        values={fields}
        onChange={(patch) => setFields((current) => ({ ...current, ...patch }))}
        wholesaleEnabled={wholesaleEnabled}
        labels={labels.fields}
        errors={fieldErrors}
        allowStandaloneClasses={false}
        showProductClassSelect={showProductClassSelect}
      />

      <p className="text-sm text-text-2">{labels.moderationNotice}</p>

      <Button
        type="button"
        size="lg"
        className="w-full"
        loading={submitting}
        loadingLabel={labels.submitting}
        onClick={() => void handleSubmit()}
      >
        {labels.submit}
      </Button>
    </div>
  );
}
