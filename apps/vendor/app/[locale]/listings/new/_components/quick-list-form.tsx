"use client";

import { useEffect, useRef, useState } from "react";

import { describeListingError } from "../_lib/listing-errors";
import {
  QUICK_LIST_FIELD_FOCUS_ORDER,
  listingFieldDomId,
  scheduleFocusFirstListingFieldError,
} from "../_lib/listing-form-focus";
import { Button, FormField, Input, Select, Textarea } from "../_lib/ui";

import {
  applyListingFieldPatch,
  DEFAULT_LISTING_FIELDS,
  ListingFields,
  listingFieldErrors,
  parseListingFieldValues,
  requiresListingEvidence,
  type ListingFieldValues,
} from "./listing-fields";
import { useDraftField } from "./product-draft";

import type { createListingClient } from "../_lib/listing-client";
import type { CategoryOption, ListingCreateResponse } from "../_lib/types";

type ListingClient = ReturnType<typeof createListingClient>;

const DEFAULT_FIELDS: ListingFieldValues = {
  ...DEFAULT_LISTING_FIELDS,
  productClass: "C",
  stockMode: "always_available",
  stockQty: "",
};

/** Errors on fields always visible on the quick-list fast path (price is outside More details). */
const QUICK_LIST_ALWAYS_VISIBLE_ERROR_KEYS = new Set([
  "title_override",
  "category_id",
  "description",
  "price_ngwee",
]);

function hasMoreDetailsFieldError(errors: Record<string, string>): boolean {
  return Object.keys(errors).some((key) => !QUICK_LIST_ALWAYS_VISIBLE_ERROR_KEYS.has(key));
}

type QuickListFormProps = {
  client: ListingClient;
  wholesaleEnabled: boolean;
  showProductClassSelect: boolean;
  onSuccess: (response: ListingCreateResponse, requiresEvidence: boolean) => void;
  onError: (message: string) => void;
  onRequestCatalog: () => void;
  labels: {
    heading: string;
    intro: string;
    titleLabel: string;
    titlePlaceholder: string;
    categoryLabel: string;
    categoryPlaceholder: string;
    descriptionLabel: string;
    descriptionHelp: string;
    descriptionInvalid: string;
    saveDraft: string;
    savingDraft: string;
    draftNotice: string;
    canonicalRequired: string;
    catalogLabel: string;
    categoriesUnavailable: string;
    fields: Parameters<typeof ListingFields>[0]["labels"];
    submitError: string;
    network?: string;
    serverFallback?: string;
    standaloneRequired: string;
    /** Listing cap reached (plan or KYC) — friendly upgrade copy. */
    listingLimit?: string;
    /** Server reasons with their own wording (banned item, closed category, …). */
    errorsByCode?: Record<string, string>;
    /** Server category/release-policy rejection (listing_policy_blocked). */
    policyBlocked?: string;
    /** "We couldn't save this draft" — structural field problems. */
    draftInvalid?: string;
    /** Server field-error code -> localized text. */
    fieldErrors?: Record<string, string>;
    translateVendorKey?: (keyWithoutPrefix: string) => string | undefined;
    required: string;
    moreDetails: string;
  };
};

export function QuickListForm({
  client,
  wholesaleEnabled,
  showProductClassSelect,
  onSuccess,
  onError,
  onRequestCatalog,
  labels,
}: QuickListFormProps) {
  const [title, setTitle] = useDraftField("title", "");
  const [description, setDescription] = useDraftField("quickDescription", "");
  const [categoryId, setCategoryId] = useDraftField("quickCategoryId", "");
  const [categories, setCategories] = useState<CategoryOption[]>([]);
  const [categoryStatus, setCategoryStatus] = useState<"loading" | "ready" | "error">("loading");
  // Normal vendors can only create standalone (One-off) drafts here, so they
  // start on Class D; admins keep the full picker and its Class C default.
  const [fields, setFields] = useDraftField(
    "quickFields",
    showProductClassSelect ? DEFAULT_FIELDS : { ...DEFAULT_FIELDS, productClass: "D" },
  );
  const [submitting, setSubmitting] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [moreDetailsOpen, setMoreDetailsOpen] = useState(false);
  const submissionInFlight = useRef(false);
  const standalone = fields.productClass === "D" || fields.productClass === "E";

  useEffect(() => {
    let cancelled = false;
    setCategoryStatus("loading");
    setCategories([]);
    void client.listCategories().then(
      (items) => {
        if (!cancelled) {
          setCategories(items);
          setCategoryStatus("ready");
        }
      },
      () => {
        if (!cancelled) setCategoryStatus("error");
      },
    );
    return () => {
      cancelled = true;
    };
  }, [client]);

  const handleSaveDraft = async () => {
    if (submissionInFlight.current) return;
    if (!standalone) {
      onError(labels.canonicalRequired);
      return;
    }
    if (categoryStatus !== "ready" || categories.length === 0) {
      onError(labels.categoriesUnavailable);
      return;
    }
    const nextErrors: Record<string, string> = {
      ...listingFieldErrors(fields, labels.fields),
    };
    if (!title.trim()) nextErrors.title_override = labels.required;
    if (!categories.some((category) => category.id === categoryId)) {
      nextErrors.category_id = labels.required;
    }
    if (Array.from(description.trim()).length < 20) {
      nextErrors.description = labels.descriptionInvalid;
    }
    if (
      fields.condition === "used" &&
      !nextErrors.defect_notes &&
      Array.from(fields.defectNotes.trim()).length < 10
    ) {
      nextErrors.defect_notes = labels.fields.defectNotesInvalid;
    }
    // Only parse once the structural checks pass: parsing an invalid unit or
    // quantity throws, which would surface as an unhandled rejection.
    const parsed = Object.keys(nextErrors).length === 0 ? parseListingFieldValues(fields) : null;
    if (
      parsed &&
      fields.productClass === "E" &&
      !nextErrors.vendor_capacity_per_week &&
      (parsed.vendorCapacityPerWeek ?? 0) < Math.max(parsed.minSteps, parsed.moq)
    ) {
      nextErrors.vendor_capacity_per_week = labels.fields.capacityInvalid;
    }
    if (!parsed || Object.keys(nextErrors).length > 0) {
      setFieldErrors(nextErrors);
      if (hasMoreDetailsFieldError(nextErrors)) {
        setMoreDetailsOpen(true);
      }
      scheduleFocusFirstListingFieldError(nextErrors, QUICK_LIST_FIELD_FOCUS_ORDER);
      onError(labels.draftInvalid ?? labels.submitError);
      return;
    }
    setFieldErrors({});

    submissionInFlight.current = true;
    setSubmitting(true);
    try {
      const requiresEvidence = requiresListingEvidence(fields);
      const response = await client.createListing({
        mode: "quick_list",
        product_id: null,
        title_override: title.trim(),
        category_id: categoryId,
        description: description.trim(),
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
        publish: false,
      });
      onSuccess(response, response.requires_evidence ?? requiresEvidence);
    } catch (caught: unknown) {
      const result = describeListingError(
        caught,
        {
          standaloneRequired: labels.standaloneRequired,
          listingLimit: labels.listingLimit,
          byCode: labels.errorsByCode,
          policyBlocked: labels.policyBlocked,
          draftInvalid: labels.draftInvalid,
          fieldErrors: labels.fieldErrors,
          network: labels.network ?? labels.submitError,
          serverFallback: labels.serverFallback ?? labels.submitError,
          translateVendorKey: labels.translateVendorKey,
        },
        "draft",
      );
      setFieldErrors(result.fields);
      scheduleFocusFirstListingFieldError(result.fields, QUICK_LIST_FIELD_FOCUS_ORDER);
      onError([result.message, ...result.unplaced].join(" "));
    } finally {
      submissionInFlight.current = false;
      setSubmitting(false);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <header className="space-y-1">
        <h2 className="font-display text-h4 text-display-ink">{labels.heading}</h2>
        <p className="text-sm text-text-2">{labels.intro}</p>
      </header>

      {!standalone ? (
        <div className="space-y-2">
          <p role="note" className="text-sm text-text-2">
            {labels.canonicalRequired}
          </p>
          <Button variant="secondary" loadingLabel={labels.catalogLabel} onClick={onRequestCatalog}>
            {labels.catalogLabel}
          </Button>
        </div>
      ) : null}

      <FormField
        id={listingFieldDomId("title_override")}
        label={labels.titleLabel}
        required
        requiredMarker="*"
        errorMessage={fieldErrors.title_override}
      >
        <Input
          value={title}
          onChange={(event) => setTitle(event.target.value)}
          placeholder={labels.titlePlaceholder}
        />
      </FormField>

      {standalone ? (
        <>
          <FormField
            id={listingFieldDomId("category_id")}
            label={labels.categoryLabel}
            required
            requiredMarker="*"
            errorMessage={fieldErrors.category_id}
          >
            <Select
              value={categoryId}
              disabled={categoryStatus !== "ready" || submitting}
              onChange={(event) => setCategoryId(event.target.value)}
            >
              <option value="">{labels.categoryPlaceholder}</option>
              {categories.map((category) => (
                <option key={category.id} value={category.id}>
                  {category.name}
                </option>
              ))}
            </Select>
          </FormField>
          {categoryStatus === "error" || (categoryStatus === "ready" && categories.length === 0) ? (
            <p role="alert" className="text-sm text-danger">
              {labels.categoriesUnavailable}
            </p>
          ) : null}
          <FormField
            id={listingFieldDomId("description")}
            label={labels.descriptionLabel}
            helpText={labels.descriptionHelp}
            required
            requiredMarker="*"
            errorMessage={fieldErrors.description}
          >
            <Textarea
              value={description}
              onChange={(event) => setDescription(event.target.value)}
            />
          </FormField>
        </>
      ) : null}

      {!showProductClassSelect ? (
        <div
          role="radiogroup"
          aria-label={labels.fields.productClassLabel}
          className="flex flex-col gap-1"
        >
          {(["D", "E"] as const).map((option) => (
            <label key={option} className="flex min-h-11 items-center gap-2 text-sm text-text">
              <input
                type="radio"
                name="standalone-product-class"
                value={option}
                checked={fields.productClass === option}
                disabled={submitting}
                onChange={() =>
                  setFields((current) => applyListingFieldPatch(current, { productClass: option }))
                }
              />
              {option === "D" ? labels.fields.classD : labels.fields.classE}
            </label>
          ))}
        </div>
      ) : null}

      <ListingFields
        values={fields}
        onChange={(patch) => setFields((current) => ({ ...current, ...patch }))}
        wholesaleEnabled={wholesaleEnabled}
        labels={labels.fields}
        errors={fieldErrors}
        allowStandaloneClasses
        showProductClassSelect={showProductClassSelect}
        optionalBehindDisclosure
        moreDetailsLabel={labels.moreDetails}
        moreDetailsOpen={moreDetailsOpen}
        onMoreDetailsOpenChange={setMoreDetailsOpen}
        moreDetailsFooter={
          standalone ? (
            <p role="note" className="text-sm text-text-2">
              {labels.draftNotice}
            </p>
          ) : null
        }
      />

      <Button
        type="button"
        size="lg"
        className="w-full"
        loading={submitting}
        disabled={!standalone || categoryStatus !== "ready" || categories.length === 0}
        loadingLabel={labels.savingDraft}
        onClick={() => void handleSaveDraft()}
      >
        {labels.saveDraft}
      </Button>
    </div>
  );
}
