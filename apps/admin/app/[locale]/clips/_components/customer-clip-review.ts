/**
 * M17 customer clips — review gates (pure functions).
 *
 * Customer clips use `pending` (not `pending_review`). Reject and takedown always
 * need a reason the author can act on.
 */

export const CUSTOMER_PENDING = "pending";
export const CUSTOMER_PUBLISHED = "published";

export type CustomerReviewSubject = {
  status: string;
  media_ready: boolean;
};

export function canApproveCustomerClip(clip: CustomerReviewSubject): boolean {
  return clip.status === CUSTOMER_PENDING && clip.media_ready;
}

export function canRejectCustomerClip(clip: CustomerReviewSubject, reason: string): boolean {
  return reason.trim().length > 0 && clip.status !== "rejected" && clip.status !== "taken_down";
}

export function canTakeDownCustomerClip(clip: CustomerReviewSubject, reason: string): boolean {
  return clip.status === CUSTOMER_PUBLISHED && reason.trim().length > 0;
}

export function customerDecisionErrorKey(code: string | undefined): string {
  switch (code) {
    case "customer_clip_transition_conflict":
    case "customer_clip_invalid_transition":
    case "clip_transition_conflict":
    case "clip_invalid_transition":
      return "conflict";
    case "customer_clip_media_not_ready":
    case "clip_media_not_ready":
      return "mediaNotReady";
    default:
      return "failed";
  }
}
