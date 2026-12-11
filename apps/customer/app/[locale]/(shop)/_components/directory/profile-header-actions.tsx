"use client";

import { useState } from "react";

import { OpenStatus, type DaySchedule } from "./business-home/open-status";
import { buildGeoDirectionsHref, buildWebDirectionsHref } from "./directions-href";

import type { ReactNode } from "react";

export type ProfileHeaderActionsLabels = {
  call: string;
  directions: string;
  directionsTo: (place: string) => string;
  copyLandmark: string;
  copyLandmarkDone: string;
  open: string;
  closed: string;
};

type BranchPin = {
  landmark: string;
  lat: number;
  lng: number;
  schedule: DaySchedule[];
};

/**
 * Call, directions, open-now chip, and landmark copy for /v/[slug] headers.
 * Phone uses the same WhatsApp MSISDN already shown via the WhatsApp CTA.
 */
export function ProfileHeaderActions({
  callHref,
  branch,
  labels,
  shareSlot,
  followSlot,
  whatsappSlot,
}: {
  callHref: string | null;
  branch: BranchPin | null;
  labels: ProfileHeaderActionsLabels;
  followSlot: ReactNode;
  whatsappSlot: ReactNode;
  shareSlot: ReactNode;
}) {
  const [copied, setCopied] = useState(false);

  async function copyLandmark() {
    if (!branch?.landmark) {
      return;
    }
    try {
      await navigator.clipboard.writeText(branch.landmark);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  }

  const secondaryButton =
    "inline-flex min-h-11 items-center justify-center gap-2 rounded border border-border bg-surface px-4 text-sm font-semibold text-text no-underline hover:border-primary focus-visible:outline-none focus-visible:shadow-focusRing";

  return (
    <div className="flex shrink-0 flex-col items-stretch gap-2 sm:items-end">
      {branch && branch.schedule.length > 0 ? (
        <OpenStatus
          schedule={branch.schedule}
          labels={{ open: labels.open, closed: labels.closed }}
        />
      ) : null}
      <div className="flex flex-wrap gap-2">
        {followSlot}
        {whatsappSlot}
        {callHref ? (
          <a className={secondaryButton} href={callHref} data-testid="bh-call">
            {labels.call}
          </a>
        ) : null}
        {branch ? (
          <>
            <a
              className={secondaryButton}
              href={buildGeoDirectionsHref(branch)}
              data-testid="bh-directions-geo"
              aria-label={labels.directionsTo(branch.landmark)}
            >
              {labels.directions}
            </a>
            <a
              className="sr-only"
              href={buildWebDirectionsHref(branch)}
              data-testid="bh-directions-web"
              rel="noopener noreferrer"
              target="_blank"
            >
              {labels.directions}
            </a>
            <button
              type="button"
              className={secondaryButton}
              onClick={copyLandmark}
              data-testid="bh-copy-landmark"
            >
              {copied ? labels.copyLandmarkDone : labels.copyLandmark}
            </button>
          </>
        ) : null}
        {shareSlot}
      </div>
    </div>
  );
}
