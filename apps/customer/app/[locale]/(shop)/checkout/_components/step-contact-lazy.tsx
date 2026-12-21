"use client";

import dynamic from "next/dynamic";
import { Suspense } from "react";

import { ContactStepSkeleton, type ContactStepLabels } from "./step-contact-chrome";

const StepContactChunk = dynamic(() => import("./step-contact").then((mod) => mod.StepContact), {
  ssr: false,
  loading: () => <div aria-hidden="true" className="min-h-48" />,
});

type Props = {
  labels: ContactStepLabels;
  onComplete: (unverifiedPhone?: string) => void;
  showIntro?: boolean;
  forcePhoneEntry?: boolean;
  initialFieldError?: string | null;
  initialUnverifiedAllowed?: boolean;
};

/** OTP + phone verification UI — off the cart checkout first-parse path. */
export function StepContactLazy({
  labels,
  onComplete,
  showIntro,
  forcePhoneEntry,
  initialFieldError,
  initialUnverifiedAllowed,
}: Props) {
  return (
    <Suspense
      fallback={
        <ContactStepSkeleton
          loadingLabel={labels.loading}
          showIntro={showIntro}
          labels={{
            countryCode: labels.countryCode,
            nationalNumber: labels.nationalNumber,
            phonePlaceholder: labels.phonePlaceholder,
          }}
        />
      }
    >
      <StepContactChunk
        labels={labels}
        onComplete={onComplete}
        showIntro={showIntro}
        forcePhoneEntry={forcePhoneEntry}
        initialFieldError={initialFieldError}
        initialUnverifiedAllowed={initialUnverifiedAllowed}
      />
    </Suspense>
  );
}
