import { ApiError } from "@vergeo/config";
import { describe, expect, it } from "vitest";

import { parseVariantSaveError } from "./variant-save-errors";

describe("parseVariantSaveError", () => {
  it("maps variants.invalid field + reason to form keys and a reason summary", () => {
    const parsed = parseVariantSaveError(
      new ApiError("variants.invalid", "Variant options are invalid", {
        status: 422,
        details: {
          field: "variants.0.image_public_id",
          reason: "imageNotOnListing",
        },
      }),
    );
    expect(parsed.summary).toEqual({
      kind: "reason",
      reasonKey: "imageNotOnListing",
    });
  });

  it("surfaces pydantic validation messages and variant field errors", () => {
    const parsed = parseVariantSaveError(
      new ApiError("validation_error", "Request validation failed", {
        status: 422,
        details: {
          fields: [
            {
              field: "variants.0.price_ngwee",
              message: "ngwee must be an integer, floats are forbidden",
            },
          ],
        },
      }),
    );
    expect(parsed.summary).toEqual({
      kind: "validationMessage",
      message: "ngwee must be an integer, floats are forbidden",
    });
    expect(parsed.errors["variants.0.price"]).toBe("invalidPrice");
  });

  it("falls back to a reason when validation fields carry no message", () => {
    const parsed = parseVariantSaveError(
      new ApiError("variants.invalid", "Variant options are invalid", {
        status: 422,
        details: {
          field: "variants",
          reason: "duplicateCombination",
          fields: [],
        },
      }),
    );
    expect(parsed.summary).toEqual({
      kind: "reason",
      reasonKey: "duplicateCombination",
    });
  });
});
