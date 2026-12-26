"use client";

import { useSession } from "@vergeo/auth/use-session";
import { createApiClient } from "@vergeo/config";
import { formatLusakaDate } from "@vergeo/i18n";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { CloudinaryImage } from "../../../../../../packages/ui/src/media/cloudinary-image";
import { getApiBaseUrl } from "../../../../lib/api-base-url";
import { VendorEmptyState, VendorErrorState } from "../../_components/async-state";
import { ListSkeleton } from "../../_components/vendor-skeletons";
import { Button } from "../../listings/new/_lib/ui";

type VendorReviewRow = {
  id: string;
  order_item_id: string;
  rating: number;
  body: string | null;
  photos: string[];
  vendor_reply: string | null;
  vendor_reply_at: string | null;
  reply_editable_until: string | null;
  item_title: string | null;
  created_at: string;
};

function StarRow({
  rating,
  starFilled,
  starEmpty,
}: {
  rating: number;
  starFilled: string;
  starEmpty: string;
}) {
  return (
    <div className="flex items-center gap-0.5" aria-hidden="true">
      {Array.from({ length: 5 }, (_, index) => (
        <span key={index} className={index < rating ? "text-warning" : "text-text-3"}>
          {index < rating ? starFilled : starEmpty}
        </span>
      ))}
    </div>
  );
}

type VendorReviewsQueueProps = {
  locale?: string;
};

export function VendorReviewsQueue({ locale = "en" }: VendorReviewsQueueProps) {
  const t = useTranslations("vendor.reviews");
  const tR = useTranslations("vendor.requests.reviews");
  const tEmpty = useTranslations("vendor.boards.states.reviews");
  const tCommon = useTranslations("common");
  const { session, loading: sessionLoading } = useSession();
  const [reviews, setReviews] = useState<VendorReviewRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const [actionError, setActionError] = useState<string | undefined>();
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [actingId, setActingId] = useState<string | null>(null);

  const loadReviews = useCallback(async () => {
    const token = session?.access_token;
    if (!token) {
      // Keep the skeleton up until the session has resolved, so a signed-in shop
      // never sees "No reviews yet" for a moment (#1606).
      if (!sessionLoading) {
        setLoading(false);
      }
      return;
    }
    setLoadFailed(false);
    setActionError(undefined);
    try {
      const client = createApiClient({
        baseUrl: getApiBaseUrl(),
        getToken: () => token,
      });
      const rows = await client.request<VendorReviewRow[]>("/reviews/vendor");
      setReviews(rows);
      setDrafts(Object.fromEntries(rows.map((row) => [row.id, row.vendor_reply ?? ""])));
    } catch {
      setReviews([]);
      setLoadFailed(true);
    } finally {
      setLoading(false);
    }
  }, [session?.access_token, sessionLoading]);

  useEffect(() => {
    void loadReviews();
  }, [loadReviews]);

  const submitReply = useCallback(
    async (reviewId: string) => {
      const token = session?.access_token;
      const reply = drafts[reviewId]?.trim();
      if (!token || !reply || actingId) {
        return;
      }
      setActingId(reviewId);
      setActionError(undefined);
      try {
        const client = createApiClient({
          baseUrl: getApiBaseUrl(),
          getToken: () => token,
        });
        const updated = await client.request<VendorReviewRow>(`/reviews/${reviewId}/reply`, {
          method: "POST",
          body: JSON.stringify({ reply }),
        });
        setReviews((current) =>
          current.map((row) => (row.id === reviewId ? { ...row, ...updated } : row)),
        );
        // Show the stored (masked) text, not what was typed (#1604).
        setDrafts((current) => ({
          ...current,
          [reviewId]: updated.vendor_reply ?? current[reviewId] ?? "",
        }));
      } catch {
        setActionError(t("errors.replyFailed"));
      } finally {
        setActingId(null);
      }
    },
    [actingId, drafts, session?.access_token, t],
  );

  if (loading) {
    return <ListSkeleton label={t("loading")} rows={2} />;
  }

  if (loadFailed) {
    return (
      <VendorErrorState
        title={tEmpty("errorTitle")}
        body={tEmpty("errorBody")}
        retryLabel={tCommon("common.retry")}
        onRetry={() => {
          setLoading(true);
          void loadReviews();
        }}
        data-testid="reviews-error-state"
      />
    );
  }

  return (
    <div className="space-y-4">
      <header className="space-y-1">
        <h1 className="font-display text-h2 text-display-ink">{t("title")}</h1>
        <p className="text-sm text-text-2">{t("intro")}</p>
      </header>

      {actionError ? (
        <p className="text-sm text-danger" role="alert">
          {actionError}
        </p>
      ) : null}

      {reviews.length === 0 ? (
        <VendorEmptyState
          illustration="no-results"
          title={tEmpty("emptyTitle")}
          body={tEmpty("emptyBody")}
          data-testid="reviews-empty-state"
        />
      ) : (
        <ul className="space-y-4">
          {reviews.map((review) => {
            const hasReply = Boolean(review.vendor_reply);
            const replyEditable =
              !hasReply ||
              (review.reply_editable_until
                ? Date.parse(review.reply_editable_until) > Date.now()
                : true);
            return (
              <li key={review.id} className="space-y-3 rounded border border-border bg-surface p-4">
                <div className="space-y-1">
                  <p className="text-sm font-medium text-display-ink">
                    {review.item_title ?? t("card.unknownItem")}
                  </p>
                  <StarRow
                    rating={review.rating}
                    starFilled={t("starFilled")}
                    starEmpty={t("starEmpty")}
                  />
                  <p className="text-sm text-text-2">
                    {tR("posted", {
                      date: formatLusakaDate(new Date(review.created_at), locale),
                    })}
                  </p>
                  {review.body ? <p className="text-sm text-text-2">{review.body}</p> : null}
                </div>

                {review.photos.length > 0 ? (
                  <div className="flex flex-wrap gap-2">
                    {review.photos.map((publicId) => (
                      // The image box is always 100% wide, so this wrapper sets its size.
                      <div key={publicId} className="size-16 shrink-0 overflow-hidden rounded-md">
                        <CloudinaryImage
                          publicId={publicId}
                          alt={t("card.photoAlt")}
                          ratio={1}
                          width={128}
                        />
                      </div>
                    ))}
                  </div>
                ) : null}

                {replyEditable ? (
                  <div className="space-y-2">
                    <label
                      htmlFor={`reply-${review.id}`}
                      className="text-sm font-medium text-display-ink"
                    >
                      {hasReply ? t("card.editReply") : t("card.replyLabel")}
                    </label>
                    <textarea
                      id={`reply-${review.id}`}
                      className="min-h-20 w-full rounded border border-border bg-bg px-3 py-2 text-sm"
                      value={drafts[review.id] ?? ""}
                      maxLength={4000}
                      onChange={(event) =>
                        setDrafts((current) => ({
                          ...current,
                          [review.id]: event.target.value,
                        }))
                      }
                    />
                    <Button
                      type="button"
                      className="min-h-11 w-full"
                      disabled={actingId === review.id || !(drafts[review.id] ?? "").trim()}
                      loading={actingId === review.id}
                      loadingLabel={t("actions.submitting")}
                      onClick={() => void submitReply(review.id)}
                    >
                      {actingId === review.id
                        ? t("actions.submitting")
                        : hasReply
                          ? t("actions.update")
                          : t("actions.submit")}
                    </Button>
                  </div>
                ) : review.vendor_reply ? (
                  <div className="rounded bg-bg-2 px-3 py-2 text-sm text-text-2">
                    <p className="font-medium text-display-ink">{t("card.yourReply")}</p>
                    <p>{review.vendor_reply}</p>
                  </div>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
