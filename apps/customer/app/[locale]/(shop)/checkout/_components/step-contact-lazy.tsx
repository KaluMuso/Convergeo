"use client";

import dynamic from "next/dynamic";
import { Suspense } from "react";

import { ContactStepSkeleton, type ContactStepLabels } from "./step-contact-chrome";

const StepContactChunk = dynamic(() => import("./step-contact").then((mod) => mod.StepContact), {
  ssr: false,
});

type Props = {
  labels: ContactStepLabels;
  onComplete: (unverifiedPhone?: string) => void;
  showIntro?: boolean;
};

/** OTP + phone verification UI — off the cart checkout first-parse path. */
export function StepContactLazy({ labels, onComplete, showIntro }: Props) {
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
      <StepContactChunk labels={labels} onComplete={onComplete} showIntro={showIntro} />
    </Suspense>
  );
}
