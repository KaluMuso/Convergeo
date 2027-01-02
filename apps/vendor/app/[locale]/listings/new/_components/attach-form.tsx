"use client";

import { useEffect, useRef, useState } from "react";

import { formatSpecValue } from "../../../../../lib/spec-value";
import { describeListingError, listingCreateErrorMessage } from "../_lib/listing-errors";
import {
  ATTACH_FIELD_FOCUS_ORDER,
  scheduleFocusFirstListingFieldError,
} from "../_lib/listing-form-focus";
import { Button, Spinner } from "../_lib/ui";

import { CommissionBanner } from "./commission-banner";
import {
  applyListingFieldPatch,
  DEFAULT_LISTING_FIELDS,
  ListingFields,
  listingFieldErrors,
  parseListingFieldValues,
  requiresListingEvidence,
} from "./listing-fields";
import { useDraftField } from "./product-draft";

import type { createListingClient } from "../_lib/listing-client";
import type { CanonicalPreview, ListingCreateResponse } from "../_lib/types";

type ListingClient = ReturnType<typeof createListingClient>;

type AttachFormProps = {
  client: ListingClient;
  productId: string;
  wholesaleEnabled: boolean;
  showProductClassSelect: boolean;
  onSuccess: (response: ListingCreateResponse, requiresEvidence: boolean) => void;
  onError: (message: string) => void;
  labels: {
    specHeading: string;
    publish: string;
    publishing: string;
    fields: Parameters<typeof ListingFields>[0]["labels"];
    commission: Parameters<typeof CommissionBanner>[0]["labels"];
    submitError: string;
    network?: string;
    serverFallback?: string;
    standaloneRequired: string;
    draftInvalid?: string;
    publishBlocked?: string;
    fieldErrors?: Record<string, string>;
    /** Listing cap reached (plan or KYC) — friendly upgrade copy. */
    listingLimit?: string;
    /** Server reasons with their own wording (banned item, closed category, …). */
    errorsByCode?: Record<string, string>;
    translateVendorKey?: (keyWithoutPrefix: string) => string | undefined;
  };
};

export function AttachForm({
  client,
  productId,
  wholesaleEnabled,
  showProductClassSelect,
  onSuccess,
  onError,
  labels,
}: AttachFormProps) {
  const [preview, setPreview] = useState<CanonicalPreview | null>(null);
  const [loadingPreview, setLoadingPreview] = useState(true);
  const [fields, setFields] = useDraftField("attachFields", DEFAULT_LISTING_FIELDS);
  const [submitting, setSubmitting] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const submissionInFlight = useRef(false);

  useEffect(() => {
    let cancelled = false;
    setLoadingPreview(true);
    void client
      .getCanonicalPreview(productId)
      .then((data) => {
        if (!cancelled) {
          setPreview(data);
          // Carry the canonical product's own class; the picker is hidden for
          // normal vendors so nothing else would set it.
          const canonicalClass = data.product_class;
          if (canonicalClass === "A" || canonicalClass === "B" || canonicalClass === "C") {
            setFields((current) =>
              current.productClass === canonicalClass
                ? current
                : applyListingFieldPatch(current, { productClass: canonicalClass }),
            );
          }
        }
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          onError(
            listingCreateErrorMessage(caught, {
              standaloneRequired: labels.standaloneRequired,
              byCode: labels.errorsByCode,
              network: labels.network ?? labels.submitError,
              serverFallback: labels.serverFallback ?? labels.submitError,
              translateVendorKey: labels.translateVendorKey,
            }),
          );
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoadingPreview(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [client, labels.submitError, onError, productId]);

  const handlePublish = async () => {
    if (submissionInFlight.current) {
      return;
    }
    const clientErrors = listingFieldErrors(fields, labels.fields);
    if (Object.keys(clientErrors).length > 0) {
      setFieldErrors(clientErrors);
      scheduleFocusFirstListingFieldError(clientErrors, ATTACH_FIELD_FOCUS_ORDER);
      onError(
        (requiresListingEvidence(fields) ? labels.draftInvalid : labels.publishBlocked) ??
          labels.submitError,
      );
      return;
    }
    setFieldErrors({});

    submissionInFlight.current = true;
    setSubmitting(true);
    try {
      const parsed = parseListingFieldValues(fields);
      const requiresEvidence = requiresListingEvidence(fields);
      const response = await client.createListing({
        mode: "attach",
        product_id: productId,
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
        publish: !requiresEvidence,
      });
      onSuccess(response, response.requires_evidence ?? requiresEvidence);
    } catch (caught: unknown) {
      const result = describeListingError(
        caught,
        {
          standaloneRequired: labels.standaloneRequired,
          draftInvalid: labels.draftInvalid,
          publishBlocked: labels.publishBlocked,
          fieldErrors: labels.fieldErrors,
          listingLimit: labels.listingLimit,
          byCode: labels.errorsByCode,
          network: labels.network ?? labels.submitError,
          serverFallback: labels.serverFallback ?? labels.submitError,
          translateVendorKey: labels.translateVendorKey,
        },
        requiresListingEvidence(fields) ? "draft" : "publish",
      );
      setFieldErrors(result.fields);
      scheduleFocusFirstListingFieldError(result.fields, ATTACH_FIELD_FOCUS_ORDER);
      onError([result.message, ...result.unplaced].join(" "));
    } finally {
      submissionInFlight.current = false;
      setSubmitting(false);
    }
  };

  if (loadingPreview) {
    return <Spinner label={labels.publishing} />;
  }

  if (!preview) {
    return null;
  }

  const specEntries = Object.entries(preview.spec);

  return (
    <div className="flex flex-col gap-4">
      <header className="space-y-1">
        <h2 className="font-display text-h4 text-display-ink">{preview.name}</h2>
        {preview.brand ? <p className="text-sm text-text-2">{preview.brand}</p> : null}
      </header>

      <CommissionBanner
        commission={preview.commission}
        categoryName={preview.category_name}
        labels={labels.commission}
      />

      {specEntries.length > 0 ? (
        <section className="rounded-lg border border-border p-3">
          <h3 className="mb-2 text-sm font-medium text-text">{labels.specHeading}</h3>
          <dl className="grid grid-cols-2 gap-2 text-sm">
            {specEntries.map(([key, value]) => (
              <div key={key}>
                <dt className="text-text-3">{key}</dt>
                <dd className="text-text">{formatSpecValue(value)}</dd>
              </div>
            ))}
          </dl>
        </section>
      ) : null}

      <ListingFields
        values={fields}
        onChange={(patch) => setFields((current) => ({ ...current, ...patch }))}
        wholesaleEnabled={wholesaleEnabled}
        labels={labels.fields}
        errors={fieldErrors}
        allowStandaloneClasses={false}
        showProductClassSelect={showProductClassSelect}
      />

      <Button
        type="button"
        size="lg"
        className="w-full"
        loading={submitting}
        loadingLabel={
          requiresListingEvidence(fields) ? labels.fields.savingDraft : labels.publishing
        }
        onClick={() => void handlePublish()}
      >
        {requiresListingEvidence(fields) ? labels.fields.saveDraft : labels.publish}
      </Button>
    </div>
  );
}
