"use client";

import { useSession } from "@vergeo/auth/use-session";
import { ApiError } from "@vergeo/config";
import { formatK } from "@vergeo/i18n";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { formatSpecValue } from "../../../../lib/spec-value";
import { VENDOR_TEXT_LINK_UNDERLINE_CLASS } from "../../../../lib/vendor-text-link";
import { VendorErrorState } from "../../_components/async-state";
import { CanonicalSearch } from "../../listings/new/_components/canonical-search";
import { createListingClient } from "../../listings/new/_lib/listing-client";
import { zmwDecimalToNgwee } from "../../listings/new/_lib/money";
import {
  createIntakeClient,
  type DraftPatch,
  type IntakeSessionDetail,
} from "../_lib/intake-client";
import { Button, FormField, Input, Select, Spinner } from "../_lib/ui";

import type { CanonicalPreview, SuggestItem } from "../../listings/new/_lib/types";

type IntakeReviewProps = {
  locale: string;
  sessionId: string;
};

/** ngwee -> the editable decimal string, without float arithmetic. */
function ngweeToDecimal(ngwee: number | null): string {
  if (ngwee === null) return "";
  const sign = ngwee < 0 ? "-" : "";
  const absolute = Math.abs(ngwee);
  const major = Math.floor(absolute / 100);
  const minor = absolute % 100;
  return `${sign}${major}.${String(minor).padStart(2, "0")}`;
}

export function IntakeReview({ locale, sessionId }: IntakeReviewProps) {
  const t = useTranslations("vendor");
  const { session, loading: sessionLoading } = useSession();
  const [detail, setDetail] = useState<IntakeSessionDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);

  const [title, setTitle] = useState("");
  const [price, setPrice] = useState("");
  const [condition, setCondition] = useState("");
  const [description, setDescription] = useState("");

  const [saving, setSaving] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [actionErrorKey, setActionErrorKey] = useState<string | null>(null);
  const [submitted, setSubmitted] = useState(false);
  const [selectedProduct, setSelectedProduct] = useState<SuggestItem | null>(null);
  const [canonical, setCanonical] = useState<CanonicalPreview | null>(null);

  const getToken = useCallback(() => session?.access_token ?? null, [session?.access_token]);
  const intakeClient = useMemo(() => createIntakeClient(getToken), [getToken]);
  const listingClient = useMemo(() => createListingClient(getToken), [getToken]);

  const hydrate = useCallback((next: IntakeSessionDetail) => {
    setDetail(next);
    setTitle(next.draft.title ?? "");
    setPrice(ngweeToDecimal(next.draft.price_ngwee));
    setCondition(next.draft.condition ?? "");
    setDescription(next.draft.description ?? "");
    setSelectedProduct(null);
    setCanonical(null);
  }, []);

  useEffect(() => {
    setCanonical(null);
    if (!selectedProduct) return;
    let cancelled = false;
    listingClient
      .getCanonicalPreview(selectedProduct.entity_id)
      .then((next) => {
        if (!cancelled) setCanonical(next);
      })
      .catch(() => {
        if (!cancelled) setActionErrorKey("intake.errors.canonicalUnavailable");
      });
    return () => {
      cancelled = true;
    };
  }, [listingClient, selectedProduct]);

  useEffect(() => {
    if (sessionLoading) return;
    if (!session) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setLoadFailed(false);
    intakeClient
      .getSession(sessionId)
      .then((next) => {
        if (!cancelled) hydrate(next);
      })
      .catch(() => {
        if (!cancelled) setLoadFailed(true);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [hydrate, intakeClient, reloadKey, session, sessionId, sessionLoading]);

  const provenanceFor = useCallback(
    (field: string) => detail?.provenance.find((entry) => entry.field_name === field) ?? null,
    [detail],
  );

  const handleSave = async () => {
    if (!detail) return;
    setSaving(true);
    setActionErrorKey(null);
    try {
      const patch: DraftPatch = {
        title: title.trim() === "" ? null : title.trim(),
        condition: condition === "" ? null : condition,
        description: description.trim() === "" ? null : description.trim(),
      };
      if (price.trim() === "") {
        patch.price_ngwee = null;
      } else {
        // Parsed as an exact integer; a bad value fails here, never silently.
        patch.price_ngwee = zmwDecimalToNgwee(price);
      }
      hydrate(await intakeClient.patchDraft(sessionId, patch));
    } catch {
      setActionErrorKey("intake.errors.saveFailed");
    } finally {
      setSaving(false);
    }
  };

  const handleSubmit = async () => {
    if (!canonical || hasUnsavedChanges) return;
    setSubmitting(true);
    setActionErrorKey(null);
    try {
      await intakeClient.submit(sessionId, canonical.product_id);
      setSubmitted(true);
      setReloadKey((key) => key + 1);
    } catch (error) {
      const key = error instanceof ApiError ? error.details.message_key : null;
      const knownKeys = [
        "canonicalRequired",
        "canonicalUnavailable",
        "unsupportedClass",
        "canonicalCategory",
        "canonicalConflict",
        "unsupported_mapping",
      ];
      setActionErrorKey(
        typeof key === "string" && knownKeys.some((name) => key === `vendor.intake.errors.${name}`)
          ? key.slice("vendor.".length)
          : "intake.errors.submitFailed",
      );
    } finally {
      setSubmitting(false);
    }
  };

  const hasUnsavedChanges =
    detail !== null &&
    (title !== (detail.draft.title ?? "") ||
      price !== ngweeToDecimal(detail.draft.price_ngwee) ||
      condition !== (detail.draft.condition ?? "") ||
      description !== (detail.draft.description ?? ""));

  if (loading || sessionLoading) {
    return (
      <div className="flex min-h-[40vh] items-center justify-center">
        <Spinner label={t("intake.loading")} />
      </div>
    );
  }

  if (loadFailed || !detail) {
    return (
      <VendorErrorState
        title={t("intake.errors.loadFailed")}
        retryLabel={t("intake.error.retry")}
        onRetry={() => setReloadKey((key) => key + 1)}
        data-testid="intake-review-error"
      />
    );
  }

  return (
    <section className="flex min-w-0 flex-col gap-5 break-words p-4" data-testid="intake-review">
      <header className="flex flex-col gap-1">
        <Link href={`/${locale}/intake`} className={VENDOR_TEXT_LINK_UNDERLINE_CLASS}>
          {t("intake.detail.back")}
        </Link>
        <h1 className="text-xl font-semibold">{t("intake.detail.title")}</h1>
        <p className="text-sm text-muted-foreground">{t("intake.detail.intro")}</p>
      </header>

      {/* Follow-ups recorded on the record — the lane never messages the vendor. */}
      {detail.pending_requests.length > 0 ? (
        <ul className="flex flex-col gap-2 rounded-lg border border-border p-3">
          {detail.pending_requests.map((request) => (
            <li key={`${request.key}-${request.field_name ?? ""}`} className="text-sm">
              {t(`intake.question.${request.key.replace(/^intake\.question\./, "")}`)}
            </li>
          ))}
        </ul>
      ) : null}

      <section className="flex flex-col gap-2">
        <h2 className="text-base font-medium">{t("intake.detail.photos")}</h2>
        {detail.media.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t("intake.detail.noPhotos")}</p>
        ) : (
          <ul className="flex flex-wrap gap-2">
            {detail.media.map((item, index) =>
              item.signed_url ? (
                <li key={item.id}>
                  {/* Short-lived signed URL over a private bucket — deliberately not
                      next/image, which would proxy and cache a quarantined asset. */}
                  <img
                    src={item.signed_url}
                    alt={t("intake.detail.photoAlt", { position: index + 1 })}
                    className="h-24 w-24 rounded object-cover"
                    loading="lazy"
                  />
                </li>
              ) : null,
            )}
          </ul>
        )}
      </section>

      <form
        className="flex flex-col gap-4"
        onSubmit={(event) => {
          event.preventDefault();
          void handleSave();
        }}
      >
        <FormField id="intake-title" label={t("intake.fields.title")}>
          <Input
            value={title}
            onChange={(event) => {
              setTitle(event.target.value);
              setSelectedProduct(null);
            }}
          />
        </FormField>
        <p className="text-xs text-muted-foreground">
          {t("intake.source.label")}:{" "}
          {t(`intake.source.${provenanceFor("title")?.source ?? "vendor_typed"}`)}
        </p>

        <FormField id="intake-price" label={t("intake.fields.price_ngwee")}>
          <Input
            inputMode="decimal"
            value={price}
            onChange={(event) => setPrice(event.target.value)}
          />
        </FormField>
        <p className="text-xs text-muted-foreground">
          {t("intake.source.label")}:{" "}
          {t(`intake.source.${provenanceFor("price_ngwee")?.source ?? "vendor_typed"}`)}
          {detail.draft.price_ngwee === null ? "" : ` · ${formatK(detail.draft.price_ngwee)}`}
        </p>

        <FormField id="intake-condition" label={t("intake.fields.condition")}>
          <Select
            value={condition}
            onChange={(event) => {
              setCondition(event.target.value);
              setSelectedProduct(null);
            }}
          >
            <option value="">—</option>
            <option value="new">{t("listings.fields.conditionNew")}</option>
            <option value="refurbished">{t("listings.fields.conditionRefurbished")}</option>
          </Select>
        </FormField>

        <FormField id="intake-description" label={t("intake.fields.description")}>
          <Input value={description} onChange={(event) => setDescription(event.target.value)} />
        </FormField>

        <Button
          type="submit"
          disabled={saving}
          loading={saving}
          loadingLabel={t("intake.detail.saving")}
        >
          {t("intake.detail.save")}
        </Button>
      </form>

      {detail.missing_fields.length > 0 ? (
        <section className="flex flex-col gap-1">
          <h2 className="text-base font-medium">{t("intake.detail.missing")}</h2>
          <ul className="list-disc pl-5 text-sm">
            {detail.missing_fields.map((field) => (
              <li key={field}>{t(`intake.fields.${field}`)}</li>
            ))}
          </ul>
        </section>
      ) : null}

      {actionErrorKey ? (
        <p role="alert" className="text-sm text-danger">
          {t(actionErrorKey)}
        </p>
      ) : null}

      {submitted || detail.listing_id ? (
        <p role="status" className="text-sm">
          {t("intake.detail.submitted")}
        </p>
      ) : (
        <section
          className="flex min-w-0 flex-col gap-3"
          aria-label={t("intake.detail.canonicalTitle")}
        >
          <h2 className="text-base font-medium">{t("intake.detail.canonicalTitle")}</h2>
          <p className="text-sm">{t("intake.detail.canonicalIntro")}</p>
          <CanonicalSearch
            client={listingClient}
            onSelect={(item) => {
              setSelectedProduct(item);
              setActionErrorKey(null);
            }}
            selectedId={selectedProduct?.entity_id ?? null}
            labels={{
              placeholder: t("listings.attach.searchPlaceholder"),
              searching: t("listings.attach.searching"),
              empty: t("listings.attach.empty"),
              failed: t("listings.errors.searchFailed"),
              hint: t("listings.attach.hint"),
            }}
          />
          {canonical ? (
            <div
              className="min-w-0 rounded-lg border border-border p-3"
              data-testid="intake-canonical-preview"
            >
              <p className="font-medium">{canonical.name}</p>
              <p className="text-sm">
                {canonical.brand} · {canonical.category_name}
              </p>
              <p className="break-all text-xs">{formatSpecValue(canonical.spec)}</p>
            </div>
          ) : null}
          {hasUnsavedChanges ? (
            <p role="status" className="text-sm">
              {t("intake.detail.saveBeforeSubmit")}
            </p>
          ) : null}
          <Button
            type="button"
            onClick={() => void handleSubmit()}
            disabled={
              !detail.submittable || !canonical || hasUnsavedChanges || saving || submitting
            }
            loading={submitting}
            loadingLabel={t("intake.detail.submitting")}
            data-testid="intake-submit"
          >
            {t("intake.detail.submit")}
          </Button>
        </section>
      )}
    </section>
  );
}
