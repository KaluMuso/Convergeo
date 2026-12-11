"use client";

import { VerticalEventPoster } from "@vergeo/ui/src/vertical-event-poster";
import { VerticalShell } from "@vergeo/ui/src/vertical-shell";
import { VerticalStickyActionBar } from "@vergeo/ui/src/vertical-sticky-action-bar";

import { isEventPosterExperienceEnabled } from "./event-poster-flags";

import type { EventPosterFlags } from "./event-poster-flags";
import type { VerticalEventPosterProps } from "@vergeo/ui/src/vertical-event-poster";
import type { ReactNode } from "react";

export type EventPosterAction = {
  /** Integer ngwee. Omit when the event has no public price. */
  priceNgwee?: number;
  priceOldNgwee?: number;
  priceAriaLabel: string;
  actionLabel: string;
  actionDisabled?: boolean;
  actionHint?: string;
  onAction?: () => void;
};

export type EventPosterExperienceProps = {
  flags: EventPosterFlags;
  poster: VerticalEventPosterProps;
  action: EventPosterAction;
  leading?: ReactNode;
  children?: ReactNode;
};

/**
 * Event detail poster: tall hero plus a sticky buy-tickets bar.
 * Renders nothing unless `verticalShellV2` and `eventsLive` are both on.
 */
export function EventPosterExperience({
  flags,
  poster,
  action,
  leading,
  children,
}: EventPosterExperienceProps) {
  if (!isEventPosterExperienceEnabled(flags)) {
    return null;
  }

  return (
    <VerticalShell
      actionBar={
        <VerticalStickyActionBar
          priceNgwee={action.priceNgwee}
          priceOldNgwee={action.priceOldNgwee}
          priceAriaLabel={action.priceAriaLabel}
          actionLabel={action.actionLabel}
          actionDisabled={action.actionDisabled}
          actionHint={action.actionHint}
          onAction={action.onAction}
        />
      }
    >
      {leading}
      <VerticalEventPoster {...poster} />
      {children}
    </VerticalShell>
  );
}
