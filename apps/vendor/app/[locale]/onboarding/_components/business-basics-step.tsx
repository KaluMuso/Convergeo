"use client";

import { useId, useState } from "react";

import {
  BASE_BUSINESS_ARCHETYPES,
  EXTENDED_BUSINESS_ARCHETYPES,
  BUSINESS_CATEGORIES,
  type BusinessArchetype,
  type BusinessCategory,
} from "../_lib/types";
import { Button, FormField, Input, Select } from "../_lib/ui";
import { useStepHeadingFocus } from "../_lib/use-step-heading-focus";

import { ContinueGate } from "./continue-gate";

import type { ChangeEvent, FormEvent } from "react";

type BusinessBasicsStepProps = {
  businessName: string;
  businessCategory: string;
  businessArchetype: string;
  onBusinessNameChange: (value: string) => void;
  onBusinessCategoryChange: (value: string) => void;
  onBusinessArchetypeChange: (value: string) => void;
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
    continue: string;
    saving: string;
    required: string;
    continueGateLead: string;
    continueGateBusinessName: string;
    continueGateArchetype: string;
    continueGateCategory: string;
  };
  saving?: boolean;
  /** Bumps when the user navigates onto this step (Continue, Back). */
  stepEnterKey: string | number;
  /** Offer transporter / institution (flag `vendor_business_types`). */
  showExtendedArchetypes?: boolean;
};

export function BusinessBasicsStep({
  businessName,
  businessCategory,
  businessArchetype,
  onBusinessNameChange,
  onBusinessCategoryChange,
  onBusinessArchetypeChange,
  onContinue,
  labels,
  saving = false,
  showExtendedArchetypes = false,
  stepEnterKey,
}: BusinessBasicsStepProps) {
  const headingRef = useStepHeadingFocus(stepEnterKey);
  const continueGateId = useId();
  // A delivery link may select transporter without opening unrelated options.
  const archetypeOptions: readonly BusinessArchetype[] = [
    ...BASE_BUSINESS_ARCHETYPES,
    ...EXTENDED_BUSINESS_ARCHETYPES.filter(
      (option) => showExtendedArchetypes || option === businessArchetype,
    ),
  ];
  // Only show "required" once the seller has touched a field, so a fresh form is not red.
  const [touched, setTouched] = useState({
    name: false,
    category: false,
    archetype: false,
  });
  const [attemptedContinue, setAttemptedContinue] = useState(false);
  const nameMissing = !businessName.trim();
  const categoryMissing = !businessCategory.trim();
  const archetypeMissing = !businessArchetype.trim();
  const canContinue = !nameMissing && !categoryMissing && !archetypeMissing && !saving;
  const showGate =
    !canContinue && (attemptedContinue || touched.name || touched.category || touched.archetype);
  const nameError =
    (attemptedContinue || touched.name) && nameMissing ? labels.required : undefined;
  const categoryError =
    (attemptedContinue || touched.category) && categoryMissing ? labels.required : undefined;
  const archetypeError =
    (attemptedContinue || touched.archetype) && archetypeMissing ? labels.required : undefined;

  const gateReasons: string[] = [];
  if (nameMissing) {
    gateReasons.push(labels.continueGateBusinessName);
  }
  if (archetypeMissing) {
    gateReasons.push(labels.continueGateArchetype);
  }
  if (categoryMissing) {
    gateReasons.push(labels.continueGateCategory);
  }

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    setAttemptedContinue(true);
    setTouched({ name: true, category: true, archetype: true });
    if (nameMissing || categoryMissing || archetypeMissing) {
      return;
    }
    onContinue();
  };

  return (
    <form className="flex flex-col gap-4" onSubmit={handleSubmit}>
      <header className="space-y-1">
        <h1
          ref={headingRef}
          tabIndex={-1}
          className="font-display text-h3 text-display-ink outline-none focus-visible:shadow-focusRing"
        >
          {labels.heading}
        </h1>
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

      <FormField
        label={labels.archetypeLabel}
        required
        requiredMarker="*"
        errorMessage={archetypeError}
      >
        <Select
          value={businessArchetype}
          onChange={(event: ChangeEvent<HTMLSelectElement>) =>
            onBusinessArchetypeChange(event.target.value)
          }
          onBlur={() => setTouched((prev) => ({ ...prev, archetype: true }))}
          error={Boolean(archetypeError)}
        >
          <option value="">{labels.archetypePlaceholder}</option>
          {archetypeOptions.map((key) => (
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

      <ContinueGate
        id={continueGateId}
        lead={labels.continueGateLead}
        reasons={gateReasons}
        visible={showGate}
      />

      <Button
        type="submit"
        className="w-full"
        loading={saving}
        loadingLabel={labels.saving}
        disabled={saving}
        aria-describedby={showGate ? continueGateId : undefined}
      >
        {labels.continue}
      </Button>
    </form>
  );
}
