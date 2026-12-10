import { ApiError } from "@vergeo/config";

import type { VariantErrorKey, VariantErrors } from "./variant-matrix";

export type VariantSaveErrorSummary =
  | { kind: "fixErrors" }
  | { kind: "reason"; reasonKey: VariantErrorKey }
  | { kind: "validationMessage"; message: string }
  | { kind: "saveFailed" };

export type ParsedVariantSaveError = {
  errors: VariantErrors;
  summary: VariantSaveErrorSummary;
};

type FieldIssue = { field?: string; message?: string; code?: string };

function readFieldIssues(error: ApiError): FieldIssue[] {
  const raw = error.details.fields;
  if (!Array.isArray(raw)) {
    return [];
  }
  const issues: FieldIssue[] = [];
  for (const item of raw) {
    if (!item || typeof item !== "object") {
      continue;
    }
    const record = item as Record<string, unknown>;
    issues.push({
      field: typeof record.field === "string" ? record.field : undefined,
      message: typeof record.message === "string" ? record.message : undefined,
      code: typeof record.code === "string" ? record.code : undefined,
    });
  }
  return issues;
}

function mapFieldToErrorKey(field: string, fallback?: string): VariantErrorKey | undefined {
  if (/^variants\.\d+\.price_ngwee$/.test(field)) return "invalidPrice";
  if (/^variants\.\d+\.stock_qty$/.test(field)) return "invalidStock";
  if (/^variants\.\d+\.sku$/.test(field)) return "invalidSku";
  if (/^variants\.\d+\.image_public_id$/.test(field)) return "imageNotOnListing";
  if (/^variants\.\d+\.compare_at_ngwee$/.test(field)) return "invalidCompareAt";
  if (/^variants\.\d+\.status$/.test(field)) return "invalidStatus";
  if (/^variants\.\d+\.options/.test(field)) return "optionPerGroup";
  if (/^groups\.\d+\.name$/.test(field)) return "groupNameRequired";
  if (/^groups\.\d+\.display$/.test(field)) return "invalidDisplay";
  if (/swatch_hex$/.test(field)) return "invalidSwatch";
  if (/^groups\.\d+\.values/.test(field)) return "valueLabelRequired";
  if (fallback && /^[a-zA-Z]+$/.test(fallback)) {
    return fallback as VariantErrorKey;
  }
  return undefined;
}

function applyFieldIssues(issues: FieldIssue[], errors: VariantErrors): void {
  for (const issue of issues) {
    const field = issue.field ?? "";
    const errorKey = mapFieldToErrorKey(field, issue.code);
    if (!errorKey) {
      continue;
    }
    const variantMatch = /^variants\.(\d+)\./.exec(field);
    if (variantMatch) {
      const index = variantMatch[1];
      if (field.endsWith("price_ngwee")) {
        errors[`variants.${index}.price`] = errorKey;
      } else if (field.endsWith("stock_qty")) {
        errors[`variants.${index}.stock`] = errorKey;
      } else if (field.endsWith("sku")) {
        errors[`variants.${index}.sku`] = errorKey;
      }
    }
    const groupName = /^groups\.(\d+)\.name$/.exec(field);
    if (groupName) {
      errors[`groups.${groupName[1]}.name`] = errorKey;
    }
    const valueField = /^groups\.(\d+)\.values\.(\d+)/.exec(field);
    if (valueField) {
      errors[`groups.${valueField[1]}.values.${valueField[2]}`] = errorKey;
    }
  }
}

function readReason(error: ApiError): VariantErrorKey | undefined {
  return typeof error.details.reason === "string"
    ? (error.details.reason as VariantErrorKey)
    : undefined;
}

/** Map a variants PUT failure into form error keys and how to summarise it. */
export function parseVariantSaveError(error: unknown): ParsedVariantSaveError {
  if (!(error instanceof ApiError)) {
    return { errors: {}, summary: { kind: "saveFailed" } };
  }

  const errors: VariantErrors = {};
  const reason = readReason(error);

  if (error.code === "variants.invalid" && reason) {
    const field = typeof error.details.field === "string" ? error.details.field : "";
    applyFieldIssues([{ field, code: reason }], errors);
    return {
      errors,
      summary:
        Object.keys(errors).length > 0
          ? { kind: "fixErrors" }
          : { kind: "reason", reasonKey: reason },
    };
  }

  const issues = readFieldIssues(error);
  if (issues.length > 0) {
    applyFieldIssues(issues, errors);
    const validationMessage = issues.find(
      (issue) => typeof issue.message === "string" && issue.message.length > 0,
    )?.message;
    if (validationMessage) {
      return {
        errors,
        summary: { kind: "validationMessage", message: validationMessage },
      };
    }
    if (reason) {
      return { errors, summary: { kind: "reason", reasonKey: reason } };
    }
    return {
      errors,
      summary: Object.keys(errors).length > 0 ? { kind: "fixErrors" } : { kind: "saveFailed" },
    };
  }

  if (reason) {
    const field = typeof error.details.field === "string" ? error.details.field : "";
    applyFieldIssues([{ field, code: reason }], errors);
    return { errors, summary: { kind: "reason", reasonKey: reason } };
  }

  return { errors: {}, summary: { kind: "saveFailed" } };
}
