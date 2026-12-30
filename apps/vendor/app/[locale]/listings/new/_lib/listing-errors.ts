import { ApiError } from "@vergeo/config";

import { vendorSubmitFailureMessage } from "../../../_lib/vendor-submit-failure";

export type ListingFieldErrors = Record<string, string>;

export type ListingErrorMessages = {
  standaloneRequired: string;
  canonicalRequired?: string;
  standaloneDetailsRequired?: string;
  policyBlocked?: string;
  /** Draft could not be saved: check the highlighted fields. */
  draftInvalid?: string;
  /** Listing could not go live: category / release / verification rules. */
  publishBlocked?: string;
  /** code -> localized text for server field errors (vendor.listings.fieldErrors). */
  fieldErrors?: Record<string, string>;
  /** Plan or KYC listing cap reached (`listing_cap_exceeded`): never a generic failure. */
  listingLimit?: string;
  /** Other known server reasons (code -> text): banned item, closed category, and so on. */
  byCode?: Record<string, string>;
  network?: string;
  serverFallback?: string;
  fallback?: string;
  translateVendorKey?: (keyWithoutPrefix: string) => string | undefined;
};

export type ListingErrorIntent = "draft" | "publish";

export type ListingErrorResult = {
  /** Summary shown above the form. */
  message: string;
  /** Field name -> message, rendered next to the input. */
  fields: ListingFieldErrors;
  /** Field-level messages that have no input on this form (shown in the summary). */
  unplaced: string[];
};

type ServerFieldIssue = { field: string; code: string; message: string };

function readFieldIssues(error: ApiError): ServerFieldIssue[] {
  const raw = error.details?.fields;
  if (!Array.isArray(raw)) return [];
  const issues: ServerFieldIssue[] = [];
  for (const item of raw) {
    if (item && typeof item === "object") {
      const record = item as Record<string, unknown>;
      if (typeof record.field === "string") {
        issues.push({
          field: record.field,
          code: typeof record.code === "string" ? record.code : "",
          message: typeof record.message === "string" ? record.message : "",
        });
      }
    }
  }
  return issues;
}

const FORM_LEVEL_FIELDS = new Set(["_form", "vendor", "evidence_images"]);

/**
 * Turn an API failure into a summary line plus per-field messages. Draft and
 * publish failures use different wording: a draft only fails on problems with
 * the fields themselves, while publish can also be blocked by category or
 * release policy.
 */
export function describeListingError(
  error: unknown,
  messages: ListingErrorMessages,
  intent: ListingErrorIntent = "draft",
): ListingErrorResult {
  const summary = listingCreateErrorMessage(error, messages, intent);
  const fields: ListingFieldErrors = {};
  const unplaced: string[] = [];
  if (error instanceof ApiError) {
    for (const issue of readFieldIssues(error)) {
      const text = messages.fieldErrors?.[issue.code] ?? issue.message;
      if (!text) continue;
      if (FORM_LEVEL_FIELDS.has(issue.field)) {
        unplaced.push(text);
      } else if (!(issue.field in fields)) {
        fields[issue.field] = text;
      }
    }
  }
  return { message: summary, fields, unplaced };
}

export function listingCreateErrorMessage(
  error: unknown,
  messages: ListingErrorMessages,
  intent: ListingErrorIntent = "draft",
): string {
  if (error instanceof ApiError && error.code === "standalone_product_class_required") {
    return messages.standaloneRequired;
  }
  if (error instanceof ApiError) {
    if (error.code === "canonical_product_required")
      return messages.canonicalRequired ?? messages.serverFallback ?? messages.fallback ?? "";
    if (error.code === "standalone_details_required")
      return (
        messages.standaloneDetailsRequired ?? messages.serverFallback ?? messages.fallback ?? ""
      );
    if (error.code === "listing_publish_blocked")
      return (
        messages.publishBlocked ??
        messages.policyBlocked ??
        messages.serverFallback ??
        messages.fallback ??
        ""
      );
    if (error.code === "listing_draft_invalid")
      return messages.draftInvalid ?? messages.serverFallback ?? messages.fallback ?? "";
    if (error.code === "listing_policy_blocked")
      return messages.policyBlocked ?? messages.serverFallback ?? messages.fallback ?? "";
    if (error.code === "listing_cap_exceeded")
      return messages.listingLimit ?? messages.serverFallback ?? messages.fallback ?? "";
    const known = messages.byCode?.[error.code];
    if (known) return known;
    // The API sends one `not_found` code for a missing product and a missing category and
    // tells them apart by the end of details.message_key.
    const messageKey = error.details?.message_key;
    if (error.code === "not_found" && typeof messageKey === "string") {
      const byKey = messages.byCode?.[messageKey.split(".").pop() ?? ""];
      if (byKey) return byKey;
    }
    // Pydantic field errors (422 validation_error) and strategy-rule failures.
    if (
      (error.code === "validation_error" || error.code === "listing_strategy_invalid") &&
      readFieldIssues(error).length > 0
    ) {
      return (
        (intent === "publish" ? messages.publishBlocked : messages.draftInvalid) ??
        messages.serverFallback ??
        messages.fallback ??
        ""
      );
    }
  }
  const serverFallback = messages.serverFallback ?? messages.fallback ?? "Something went wrong.";
  return vendorSubmitFailureMessage(error, {
    network: messages.network ?? messages.fallback ?? serverFallback,
    serverFallback,
    translateVendorKey: messages.translateVendorKey,
  });
}
