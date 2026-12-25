"use client";

import { createApiClient } from "@vergeo/config";
import { Button } from "@vergeo/ui/src/button";
import { FormField } from "@vergeo/ui/src/form-field";
import { Input } from "@vergeo/ui/src/input";
import { Textarea } from "@vergeo/ui/src/textarea";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";

import { getApiBaseUrl } from "../../../../../lib/api-base-url";
import { useSession } from "../../../../../lib/customer-session";

import { FALLBACK_JOB_CATEGORIES, matchCategory, type JobCategory } from "./job-categories";

const BUDGET_BANDS = ["under_500", "500_2000", "2000_5000", "over_5000", "flexible"] as const;

type BudgetBand = (typeof BUDGET_BANDS)[number];

type DraftJob = {
  category: string;
  description: string;
  service_area: string;
  preferred_date: string;
  budget_band: BudgetBand;
};

type JobBroadcastSummary = {
  matched_count: number;
  notified_count: number;
  capped: boolean;
  no_match: boolean;
  admin_flagged: boolean;
  message_key: string;
};

type CreateJobResponse = {
  job: {
    id: string;
    broadcast?: JobBroadcastSummary | null;
  };
};

type PostJobFormProps = {
  locale: string;
  /** Category to preselect, e.g. forwarded from a service page's "Request quote" link. */
  initialCategory?: string;
  /** Published categories; the original eight when they could not be read. */
  categories?: readonly JobCategory[];
};

const DRAFT_STORAGE_KEY = "vergeo5:post-job-draft";

function readDraft(): Partial<DraftJob> | null {
  if (typeof window === "undefined") {
    return null;
  }
  try {
    const raw = window.localStorage.getItem(DRAFT_STORAGE_KEY);
    if (!raw) {
      return null;
    }
    const value: unknown = JSON.parse(raw);
    if (!value || typeof value !== "object" || Array.isArray(value)) {
      return null;
    }
    const fields = value as Record<string, unknown>;
    // Validate each field independently so one corrupt field cannot discard valid input.
    return {
      category: typeof fields.category === "string" ? fields.category : undefined,
      description: typeof fields.description === "string" ? fields.description : undefined,
      service_area: typeof fields.service_area === "string" ? fields.service_area : undefined,
      preferred_date:
        typeof fields.preferred_date === "string" &&
        /^\d{4}-\d{2}-\d{2}$/.test(fields.preferred_date) &&
        !Number.isNaN(Date.parse(fields.preferred_date)) &&
        new Date(fields.preferred_date).toISOString().slice(0, 10) === fields.preferred_date
          ? fields.preferred_date
          : undefined,
      budget_band:
        typeof fields.budget_band === "string" &&
        (BUDGET_BANDS as readonly string[]).includes(fields.budget_band)
          ? (fields.budget_band as BudgetBand)
          : undefined,
    };
  } catch {
    return null;
  }
}

function writeDraft(draft: DraftJob): boolean {
  try {
    window.localStorage.setItem(DRAFT_STORAGE_KEY, JSON.stringify(draft));
    return true;
  } catch {
    return false;
  }
}

function draftSnapshot(): string | null {
  try {
    return window.localStorage.getItem(DRAFT_STORAGE_KEY);
  } catch {
    return null;
  }
}

function clearDraft(snapshot: string | null): void {
  try {
    // A pending request must not remove a newer draft written after navigation.
    if (snapshot !== null && window.localStorage.getItem(DRAFT_STORAGE_KEY) === snapshot) {
      window.localStorage.removeItem(DRAFT_STORAGE_KEY);
    }
  } catch {
    // Local cleanup cannot turn a confirmed server success into a retryable failure.
  }
}

export function PostJobForm({
  locale,
  initialCategory,
  categories = FALLBACK_JOB_CATEGORIES,
}: PostJobFormProps) {
  const t = useTranslations("services");
  const { session, loading: sessionLoading } = useSession();
  const draft = useMemo(() => readDraft(), []);
  const categoryLabel = (item: JobCategory): string => {
    const key = `categories.${item.slug}`;
    return t.has(key as never) ? t(key as never) : item.name;
  };

  const [category, setCategory] = useState(
    () =>
      matchCategory(initialCategory, categories) ??
      matchCategory(draft?.category, categories) ??
      matchCategory("home-services", categories) ??
      categories[0]?.slug ??
      "",
  );
  const [description, setDescription] = useState(draft?.description ?? "");
  const [serviceArea, setServiceArea] = useState(draft?.service_area ?? "");
  const [preferredDate, setPreferredDate] = useState(draft?.preferred_date ?? "");
  const [budgetBand, setBudgetBand] = useState<BudgetBand>(draft?.budget_band ?? "flexible");
  const [submitting, setSubmitting] = useState(false);
  const [draftSaved, setDraftSaved] = useState(false);
  const submission = useRef<"idle" | "pending" | "succeeded">("idle");
  const mounted = useRef(false);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  const persistDraft = useCallback(() => {
    setDraftSaved(
      writeDraft({
        category,
        description,
        service_area: serviceArea,
        preferred_date: preferredDate,
        budget_band: budgetBand,
      }),
    );
  }, [budgetBand, category, description, preferredDate, serviceArea]);

  useEffect(() => {
    if (!session?.access_token && submission.current === "idle") {
      persistDraft();
    }
  }, [persistDraft, session?.access_token]);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (submission.current !== "idle") {
      return;
    }
    setErrorMessage(null);
    setSuccessMessage(null);

    if (!description.trim() || !serviceArea.trim()) {
      setErrorMessage(t("postJob.errors.required"));
      return;
    }

    if (!session?.access_token) {
      persistDraft();
      setErrorMessage(t("postJob.authRequired"));
      return;
    }

    submission.current = "pending";
    setSubmitting(true);
    const snapshot = draftSnapshot();
    try {
      const client = createApiClient({
        baseUrl: getApiBaseUrl(),
        getToken: () => session.access_token,
      });
      const response = await client.request<CreateJobResponse>("/jobs", {
        method: "POST",
        body: JSON.stringify({
          category,
          description: description.trim(),
          service_area: serviceArea.trim(),
          preferred_date: preferredDate || null,
          budget_band: budgetBand,
          photo_paths: [],
        }),
      });
      submission.current = "succeeded";
      clearDraft(snapshot);
      if (!mounted.current) {
        return;
      }
      setDraftSaved(false);
      const broadcast = response.job.broadcast;
      if (broadcast?.no_match) {
        setSuccessMessage(t("postJob.ack.noMatch"));
      } else {
        setSuccessMessage(t("postJob.ack.sent"));
      }
    } catch {
      submission.current = "idle";
      if (mounted.current) {
        setErrorMessage(t("postJob.errors.generic"));
      }
    } finally {
      if (mounted.current) {
        setSubmitting(false);
      }
    }
  };

  if (sessionLoading) {
    return (
      <p
        className="font-body text-sm text-text-3"
        role="status"
        aria-live="polite"
        aria-busy="true"
      >
        {t("postJob.submitting")}
      </p>
    );
  }

  return (
    <form
      className="mx-auto flex w-full min-w-0 max-w-[360px] flex-col gap-4"
      onSubmit={handleSubmit}
      aria-label={t("postJob.title")}
    >
      <header className="space-y-1">
        <h1 className="font-display text-h1 text-display-ink">{t("postJob.title")}</h1>
        <p className="font-body text-sm text-text-2">{t("postJob.subtitle")}</p>
      </header>

      {!session?.access_token ? (
        <div className="rounded-lg border border-border bg-bg-2 p-3">
          <p className="font-body text-sm text-text-2">
            {draftSaved ? t("postJob.draftSaved") : t("postJob.authRequired")}
          </p>
          <Link
            href={`/${locale}/login?next=/${locale}/services/post-job`}
            className="mt-2 inline-flex min-h-11 items-center rounded-sm font-body text-sm font-medium text-primary underline underline-offset-2 focus-visible:outline-none focus-visible:shadow-focusRing"
          >
            {t("postJob.authCta")}
          </Link>
        </div>
      ) : null}

      <FormField id="post-job-category" label={t("postJob.category.label")}>
        <select
          id="post-job-category"
          className="min-h-11 w-full rounded-md border border-border bg-surface px-3 font-body text-sm text-text focus-visible:outline-none focus-visible:shadow-focusRing"
          value={category}
          onChange={(event) => setCategory(event.target.value)}
          required
        >
          {categories
            .filter((item) => !item.parent_slug)
            .map((item) => {
              const children = categories.filter((child) => child.parent_slug === item.slug);
              const option = (
                <option key={item.slug} value={item.slug}>
                  {categoryLabel(item)}
                </option>
              );
              return children.length === 0 ? (
                option
              ) : (
                <optgroup key={item.slug} label={categoryLabel(item)}>
                  {option}
                  {children.map((child) => (
                    <option key={child.slug} value={child.slug}>
                      {categoryLabel(child)}
                    </option>
                  ))}
                </optgroup>
              );
            })}
        </select>
      </FormField>

      <FormField id="post-job-description" label={t("postJob.description.label")}>
        <Textarea
          id="post-job-description"
          value={description}
          onChange={(event) => setDescription(event.target.value)}
          placeholder={t("postJob.description.placeholder")}
          rows={4}
          required
          minLength={10}
        />
      </FormField>

      <FormField id="post-job-area" label={t("postJob.serviceArea.label")}>
        <Input
          id="post-job-area"
          value={serviceArea}
          onChange={(event) => setServiceArea(event.target.value)}
          placeholder={t("postJob.serviceArea.placeholder")}
          required
        />
      </FormField>

      <FormField id="post-job-date" label={t("postJob.preferredDate.label")}>
        <Input
          id="post-job-date"
          type="date"
          value={preferredDate}
          onChange={(event) => setPreferredDate(event.target.value)}
        />
      </FormField>

      <FormField id="post-job-budget" label={t("postJob.budgetBand.label")}>
        <select
          id="post-job-budget"
          className="min-h-11 w-full rounded-md border border-border bg-surface px-3 font-body text-sm text-text focus-visible:outline-none focus-visible:shadow-focusRing"
          value={budgetBand}
          onChange={(event) => setBudgetBand(event.target.value as BudgetBand)}
          required
        >
          {BUDGET_BANDS.map((value) => (
            <option key={value} value={value}>
              {t(`postJob.budgetBand.${value}`)}
            </option>
          ))}
        </select>
      </FormField>

      <div className="space-y-1">
        <p className="font-body text-sm font-medium text-text">{t("postJob.photos.label")}</p>
        <p className="font-body text-xs text-text-3">{t("postJob.photos.help")}</p>
      </div>

      {errorMessage ? (
        <p className="font-body text-sm text-danger" role="alert">
          {errorMessage}
        </p>
      ) : null}
      {successMessage ? (
        <p className="font-body text-sm text-success" role="status">
          {successMessage}
        </p>
      ) : null}

      <Button
        type="submit"
        className="min-h-11 w-full"
        disabled={submitting || successMessage !== null}
        loading={submitting}
        loadingLabel={t("postJob.submitting")}
      >
        {submitting ? t("postJob.submitting") : t("postJob.submit")}
      </Button>
    </form>
  );
}
