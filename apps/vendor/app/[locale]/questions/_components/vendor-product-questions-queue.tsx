"use client";

import { useSession } from "@vergeo/auth/use-session";
import { ApiError, createApiClient } from "@vergeo/config";
import { formatLusakaDate } from "@vergeo/i18n";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { getApiBaseUrl } from "../../../../lib/api-base-url";
import { getCustomerProductUrl } from "../../../../lib/customer-app";
import { VendorEmptyState, VendorErrorState } from "../../_components/async-state";
import { ListSkeleton } from "../../_components/vendor-skeletons";
import { Button } from "../../listings/new/_lib/ui";

const ANSWER_MIN = 2;
const ANSWER_MAX = 1000;

type PendingQuestion = {
  id: string;
  body: string;
  product_id: string;
  product_slug: string | null;
  created_at: string | null;
};

type VendorProductQuestionsQueueProps = {
  locale: string;
};

export function VendorProductQuestionsQueue({ locale }: VendorProductQuestionsQueueProps) {
  const t = useTranslations("vendor.productQuestions");
  const tR = useTranslations("vendor.requests.productQuestions");
  const tCommon = useTranslations("common");
  const { session, loading: sessionLoading } = useSession();
  const [questions, setQuestions] = useState<PendingQuestion[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [actingId, setActingId] = useState<string | null>(null);
  const [actingKind, setActingKind] = useState<"approve" | "answer" | null>(null);

  const loadQuestions = useCallback(async () => {
    const token = session?.access_token;
    if (!token) {
      // Keep the skeleton while the session is still resolving: "no questions" would be a guess.
      if (!sessionLoading) {
        setLoading(false);
      }
      return;
    }
    setLoadError(false);
    try {
      const client = createApiClient({
        baseUrl: getApiBaseUrl(),
        getToken: () => token,
      });
      const rows = await client.request<PendingQuestion[]>("/vendor/product-questions");
      setQuestions(rows);
      setDrafts((current) => {
        const next = { ...current };
        for (const row of rows) {
          if (next[row.id] === undefined) {
            next[row.id] = "";
          }
        }
        return next;
      });
    } catch {
      setLoadError(true);
    } finally {
      setLoading(false);
    }
  }, [session?.access_token, sessionLoading]);

  useEffect(() => {
    void loadQuestions();
  }, [loadQuestions]);

  const handleStale = useCallback(() => {
    setStatusMessage(t("errors.alreadyHandled"));
    void loadQuestions();
  }, [loadQuestions, t]);

  const approve = useCallback(
    async (questionId: string) => {
      const token = session?.access_token;
      if (!token || actingId) {
        return;
      }
      setActingId(questionId);
      setActingKind("approve");
      setStatusMessage(null);
      try {
        const client = createApiClient({
          baseUrl: getApiBaseUrl(),
          getToken: () => token,
        });
        await client.request(`/questions/${questionId}/review`, {
          method: "POST",
          body: JSON.stringify({ status: "published" }),
        });
        setQuestions((current) => current.filter((row) => row.id !== questionId));
        setStatusMessage(t("status.approved"));
      } catch (caught) {
        if (caught instanceof ApiError && (caught.status === 409 || caught.status === 404)) {
          handleStale();
        } else {
          setStatusMessage(t("errors.actionFailed"));
        }
      } finally {
        setActingId(null);
        setActingKind(null);
      }
    },
    [actingId, handleStale, session?.access_token, t],
  );

  const submitAnswer = useCallback(
    async (questionId: string) => {
      const token = session?.access_token;
      const body = drafts[questionId]?.trim() ?? "";
      if (!token || actingId || body.length < ANSWER_MIN) {
        return;
      }
      setActingId(questionId);
      setActingKind("answer");
      setStatusMessage(null);
      try {
        const client = createApiClient({
          baseUrl: getApiBaseUrl(),
          getToken: () => token,
        });
        await client.request(`/questions/${questionId}/answers`, {
          method: "POST",
          body: JSON.stringify({ body }),
        });
        setQuestions((current) => current.filter((row) => row.id !== questionId));
        setStatusMessage(t("status.answered"));
      } catch (caught) {
        if (caught instanceof ApiError && (caught.status === 409 || caught.status === 404)) {
          handleStale();
        } else {
          setStatusMessage(t("errors.actionFailed"));
        }
      } finally {
        setActingId(null);
        setActingKind(null);
      }
    },
    [actingId, drafts, handleStale, session?.access_token, t],
  );

  if (loading) {
    return <ListSkeleton label={t("loading")} rows={2} />;
  }

  if (loadError) {
    return (
      <VendorErrorState
        title={t("errors.loadTitle")}
        body={t("errors.loadFailed")}
        retryLabel={tCommon("common.retry")}
        onRetry={() => {
          setLoading(true);
          void loadQuestions();
        }}
      />
    );
  }

  return (
    <div className="space-y-4">
      <header className="space-y-1">
        <h1 className="font-display text-h2 text-display-ink">{t("title")}</h1>
        <p className="text-sm text-text-2">{t("intro")}</p>
      </header>

      {questions.length > 0 ? (
        <p className="text-sm text-text-2" aria-live="polite" aria-atomic="true">
          {t("results", { count: questions.length })}
        </p>
      ) : null}

      {statusMessage ? (
        <p className="text-sm text-text-2" role="status" aria-live="polite">
          {statusMessage}
        </p>
      ) : null}

      {questions.length === 0 ? (
        <VendorEmptyState title={t("empty")} data-testid="vendor-questions-empty" />
      ) : (
        <ul className="space-y-3">
          {questions.map((question) => {
            const productUrl =
              question.product_slug !== null
                ? getCustomerProductUrl(locale, question.product_slug)
                : null;
            const answerDraft = drafts[question.id] ?? "";
            const answerValid = answerDraft.trim().length >= ANSWER_MIN;
            const isActing = actingId === question.id;
            return (
              <li
                key={question.id}
                className="space-y-3 rounded-xl border border-border bg-surface p-4 shadow-1"
                data-testid="vendor-question-card"
              >
                <div className="space-y-1">
                  {question.created_at ? (
                    <p className="text-xs text-text-3">
                      {tR("posted", {
                        date: formatLusakaDate(new Date(question.created_at), locale),
                      })}
                    </p>
                  ) : null}
                  <p className="text-sm font-medium text-display-ink">{question.body}</p>
                  {productUrl ? (
                    <Link
                      href={productUrl}
                      className="inline-flex min-h-11 items-center text-sm font-medium text-primary"
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      {t("card.productLink")}
                    </Link>
                  ) : (
                    <p className="text-sm text-text-3">{t("card.productUnknown")}</p>
                  )}
                </div>

                <div className="grid grid-cols-1 gap-2">
                  <Button
                    type="button"
                    variant="secondary"
                    className="min-h-11 w-full"
                    disabled={Boolean(actingId)}
                    loading={isActing && actingKind === "approve"}
                    loadingLabel={t("actions.approving")}
                    onClick={() => void approve(question.id)}
                  >
                    {t("actions.approve")}
                  </Button>
                </div>

                <div className="space-y-2 border-t border-border pt-3">
                  <label
                    htmlFor={`answer-${question.id}`}
                    className="text-sm font-medium text-display-ink"
                  >
                    {t("card.answerLabel")}
                  </label>
                  <textarea
                    id={`answer-${question.id}`}
                    className="min-h-24 w-full rounded-xl border border-border bg-bg px-3 py-2 text-sm text-text"
                    maxLength={ANSWER_MAX}
                    value={answerDraft}
                    onChange={(event) =>
                      setDrafts((current) => ({
                        ...current,
                        [question.id]: event.target.value,
                      }))
                    }
                  />
                  <Button
                    type="button"
                    className="min-h-11 w-full"
                    disabled={Boolean(actingId) || !answerValid}
                    loading={isActing && actingKind === "answer"}
                    loadingLabel={t("actions.submitting")}
                    onClick={() => void submitAnswer(question.id)}
                  >
                    {t("actions.publishAnswer")}
                  </Button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
