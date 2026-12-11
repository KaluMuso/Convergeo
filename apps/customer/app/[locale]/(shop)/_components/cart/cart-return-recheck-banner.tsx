"use client";

import { Button } from "@vergeo/ui/src/button";

import { ChangeNotices, type ChangeNoticeLabels } from "./change-notices";
import { setStoreState, useCartStore } from "./cart-store";

type CartReturnRecheckBannerProps = {
  title: string;
  dismissLabel: string;
  labels: ChangeNoticeLabels;
  titleByListingId?: Record<string, string>;
};

export function CartReturnRecheckBanner({
  title,
  dismissLabel,
  labels,
  titleByListingId,
}: CartReturnRecheckBannerProps) {
  const { returnRecheckNotices, returnRecheckDismissed } = useCartStore();
  if (returnRecheckDismissed || returnRecheckNotices.length === 0) {
    return null;
  }

  return (
    <div className="flex flex-col gap-2" data-testid="cart-return-recheck-banner">
      <div className="flex items-start justify-between gap-3">
        <p className="text-sm font-semibold text-text">{title}</p>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="shrink-0"
          onClick={() => setStoreState({ returnRecheckDismissed: true })}
        >
          {dismissLabel}
        </Button>
      </div>
      <ChangeNotices
        notices={returnRecheckNotices}
        labels={{ ...labels, title: "" }}
        titleByListingId={titleByListingId}
      />
    </div>
  );
}
