"use client";

import { useState } from "react";

import {
  BUSINESS_ARCHETYPES,
  BUSINESS_CATEGORIES,
  VENDOR_BUSINESS_TYPES,
  type BusinessArchetype,
  type BusinessCategory,
  type VendorBusinessType,
} from "../_lib/types";
import { Button, FormField, Input, Select } from "../_lib/ui";

import type { ChangeEvent, FormEvent } from "react";

type BusinessBasicsStepProps = {
  businessName: string;
  businessCategory: string;
  businessArchetype: string;
  vendorBusinessType: string;
  typeViewsMode?: boolean;
  onBusinessNameChange: (value: string) => void;
  onBusinessCategoryChange: (value: string) => void;
  onBusinessArchetypeChange: (value: string) => void;
  onVendorBusinessTypeChange: (value: string) => void;
  onContinue: () => void;
  labels: {
    heading: string;
    intro: string;
    nameLabel: string;
    namePlaceholder: string;
    categoryLabel: string;
    categoryPlaceholder: string;
    categories: Record<BusinessCategory, string>;
    archetypeLabel: string;
    archetypePlaceholder: string;
    archetypes: Record<BusinessArchetype, string>;
    vendorTypes: Record<VendorBusinessType, string>;
    continue: string;
    saving: string;
    required: string;
  };
  saving?: boolean;
};

export function BusinessBasicsStep({
  businessName,
  businessCategory,
  businessArchetype,
  vendorBusinessType,
  typeViewsMode = false,
  onBusinessNameChange,
  onBusinessCategoryChange,
  onBusinessArchetypeChange,
  onVendorBusinessTypeChange,
  onContinue,
  labels,
  saving = false,
}: BusinessBasicsStepProps) {
  // Only show "required" once the seller has touched a field, so a fresh form is not red.
  const [touched, setTouched] = useState({
    name: false,
    category: false,
    archetype: false,
    vendorType: false,
  });
  const nameMissing = !businessName.trim();
  const categoryMissing = !businessCategory.trim();
  const kindValue = typeViewsMode ? vendorBusinessType : businessArchetype;
  const kindMissing = !kindValue.trim();
  const nameError = touched.name && nameMissing ? labels.required : undefined;
  const categoryError = touched.category && categoryMissing ? labels.required : undefined;
  const kindError =
    (typeViewsMode ? touched.vendorType : touched.archetype) && kindMissing
      ? labels.required
      : undefined;

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (nameMissing || categoryMissing || kindMissing) {
      return;
    }
    onContinue();
  };

  return (
    <form className="flex flex-col gap-4" onSubmit={handleSubmit} aria-label="Business basics">
      <header className="space-y-1">
        <h1 className="font-display text-h3 text-display-ink">{labels.heading}</h1>
        <p className="text-sm text-text-2">{labels.intro}</p>
      </header>

      <FormField label={labels.nameLabel} required requiredMarker="*" errorMessage={nameError}>
        <Input
          value={businessName}
          onChange={(event: ChangeEvent<HTMLInputElement>) =>
            onBusinessNameChange(event.target.value)
          }
          onBlur={() => setTouched((prev) => ({ ...prev, name: true }))}
          placeholder={labels.namePlaceholder}
          autoComplete="organization"
          error={Boolean(nameError)}
        />
      </FormField>

      <FormField label={labels.archetypeLabel} required requiredMarker="*" errorMessage={kindError}>
        <Select
          value={kindValue}
          onChange={(event: ChangeEvent<HTMLSelectElement>) => {
            if (typeViewsMode) {
              onVendorBusinessTypeChange(event.target.value);
            } else {
              onBusinessArchetypeChange(event.target.value);
            }
          }}
          onBlur={() =>
            setTouched((prev) =>
              typeViewsMode ? { ...prev, vendorType: true } : { ...prev, archetype: true },
            )
          }
          error={Boolean(kindError)}
          aria-labelledby={
            typeViewsMode ? "onboarding-vendor-business-type" : "onboarding-business-archetype"
          }
          id={typeViewsMode ? "onboarding-vendor-business-type" : "onboarding-business-archetype"}
        >
          <option value="">{labels.archetypePlaceholder}</option>
          {typeViewsMode
            ? VENDOR_BUSINESS_TYPES.map((key) => (
                <option key={key} value={key}>
                  {labels.vendorTypes[key]}
                </option>
              ))
            : BUSINESS_ARCHETYPES.map((key) => (
                <option key={key} value={key}>
                  {labels.archetypes[key]}
                </option>
              ))}
        </Select>
      </FormField>

      <FormField
        label={labels.categoryLabel}
        required
        requiredMarker="*"
        errorMessage={categoryError}
      >
        <Select
          value={businessCategory}
          onChange={(event: ChangeEvent<HTMLSelectElement>) =>
            onBusinessCategoryChange(event.target.value)
          }
          onBlur={() => setTouched((prev) => ({ ...prev, category: true }))}
          error={Boolean(categoryError)}
        >
          <option value="">{labels.categoryPlaceholder}</option>
          {BUSINESS_CATEGORIES.map((key) => (
            <option key={key} value={key}>
              {labels.categories[key]}
            </option>
          ))}
        </Select>
      </FormField>

      <Button
        type="submit"
        className="w-full"
        loading={saving}
        loadingLabel={labels.saving}
        disabled={nameMissing || categoryMissing || kindMissing}
      >
        {labels.continue}
      </Button>
    </form>
  );
}
