"use client";

import { VENDOR_TEXT_LINK_CLASS } from "../../../../lib/vendor-text-link";
import { Button } from "../_lib/ui";
import { useStepHeadingFocus } from "../_lib/use-step-heading-focus";

type ReviewStepProps = {
  businessName: string;
  businessCategory: string;
  businessCategoryLabel: string;
  businessArchetype: string;
  businessArchetypeLabel: string;
  momoPhone: string;
  nrcUploaded: boolean;
  selfieUploaded: boolean;
  onEditBusiness: () => void;
  onEditDocs: () => void;
  onSubmit: () => void;
  labels: {
    heading: string;
    intro: string;
    businessSection: string;
    businessNameLabel: string;
    businessCategoryLabel: string;
    businessArchetypeLabel: string;
    docsSection: string;
    momoSection: string;
    nrcUploaded: string;
    selfieUploaded: string;
    notUploaded: string;
    submit: string;
    submitting: string;
    editBusiness: string;
    editDocs: string;
    gateNotice: string;
  };
  submitting?: boolean;
  stepEnterKey: string | number;
};

export function ReviewStep({
  businessName,
  businessCategory,
  businessCategoryLabel,
  businessArchetype,
  businessArchetypeLabel,
  momoPhone,
  nrcUploaded,
  selfieUploaded,
  onEditBusiness,
  onEditDocs,
  onSubmit,
  labels,
  submitting = false,
  stepEnterKey,
}: ReviewStepProps) {
  const headingRef = useStepHeadingFocus(stepEnterKey);

  return (
    <div className="flex flex-col gap-4">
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

      <section className="rounded border border-border p-4">
        <div className="mb-2 flex items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-text">{labels.businessSection}</h2>
          <button type="button" className={VENDOR_TEXT_LINK_CLASS} onClick={onEditBusiness}>
            {labels.editBusiness}
          </button>
        </div>
        <dl className="m-0 space-y-1 text-sm">
          <div>
            <dt className="text-text-3">{labels.businessNameLabel}</dt>
            <dd className="font-medium text-text">{businessName}</dd>
          </div>
          <div>
            <dt className="text-text-3">{labels.businessCategoryLabel}</dt>
            <dd className="text-text">{businessCategoryLabel || businessCategory}</dd>
          </div>
          <div>
            <dt className="text-text-3">{labels.businessArchetypeLabel}</dt>
            <dd className="text-text">{businessArchetypeLabel || businessArchetype}</dd>
          </div>
        </dl>
      </section>

      <section className="rounded border border-border p-4">
        <div className="mb-2 flex items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-text">{labels.docsSection}</h2>
          <button type="button" className={VENDOR_TEXT_LINK_CLASS} onClick={onEditDocs}>
            {labels.editDocs}
          </button>
        </div>
        <ul className="m-0 list-none space-y-1 p-0 text-sm">
          <li className={nrcUploaded ? "text-success" : "text-danger"}>
            {nrcUploaded ? labels.nrcUploaded : labels.notUploaded}
          </li>
          <li className={selfieUploaded ? "text-success" : "text-danger"}>
            {selfieUploaded ? labels.selfieUploaded : labels.notUploaded}
          </li>
        </ul>
      </section>

      <section className="rounded border border-border p-4">
        <h2 className="mb-1 text-sm font-semibold text-text">{labels.momoSection}</h2>
        <p className="m-0 text-sm text-text">{momoPhone}</p>
      </section>

      <p className="rounded bg-primary-tint px-3 py-2 text-sm text-primary">{labels.gateNotice}</p>

      <Button
        type="button"
        className="w-full"
        loading={submitting}
        loadingLabel={labels.submitting}
        onClick={onSubmit}
      >
        {labels.submit}
      </Button>
    </div>
  );
}
