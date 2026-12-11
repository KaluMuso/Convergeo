"use client";

import { useSession } from "@vergeo/auth/use-session";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { createCustomerClipsClient } from "../../../../../lib/customer-clips/client";
import {
  MAX_CUSTOMER_CLIP_BYTES,
  readVideoDuration,
  uploadToCloudinary,
  validateCustomerClipDuration,
  validateCustomerClipFile,
  type FileProblem,
} from "../../../../../lib/customer-clips/upload";

import { EligibilityPanel } from "./eligibility-panel";

import type {
  CustomerClipEligibility,
  SignedCustomerClipUpload,
} from "../../../../../lib/customer-clips/types";

const PROBLEM_KEY: Record<FileProblem, string> = {
  not_video: "share.errors.notVideo",
  too_large: "share.errors.tooLarge",
  too_long: "share.errors.tooLong",
};

type Step = "loading" | "eligibility" | "consent" | "upload" | "done";

function formatMb(bytes: number): string {
  return `${(bytes / 1_048_576).toFixed(1)} MB`;
}

function ShareUploadPanel({
  locale,
  guidelinesVersion,
  onDone,
}: {
  locale: string;
  guidelinesVersion: string;
  onDone: () => void;
}) {
  const t = useTranslations("customerClips");
  const { session } = useSession();
  const getToken = useCallback(() => session?.access_token ?? null, [session?.access_token]);
  const client = useMemo(() => createCustomerClipsClient(getToken), [getToken]);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [duration, setDuration] = useState<number | null>(null);
  const [caption, setCaption] = useState("");
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [phase, setPhase] = useState<"idle" | "creating" | "uploading" | "failed">("idle");
  const [percent, setPercent] = useState(0);
  const [errorKey, setErrorKey] = useState<string | null>(null);
  const [errorValues, setErrorValues] = useState<Record<string, string>>({});
  const [signed, setSigned] = useState<SignedCustomerClipUpload | null>(null);
  const [cameraDenied, setCameraDenied] = useState(false);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  const fail = useCallback((key: string, values: Record<string, string> = {}) => {
    setErrorKey(key);
    setErrorValues(values);
    setPhase("failed");
  }, []);

  const onSelect = useCallback(
    async (selected: File | null) => {
      setErrorKey(null);
      setSigned(null);
      setPercent(0);
      setPhase("idle");
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      setPreviewUrl(null);
      if (!selected) {
        setFile(null);
        return;
      }
      const problem = validateCustomerClipFile(selected);
      if (problem) {
        setFile(null);
        fail(PROBLEM_KEY[problem], { size: formatMb(selected.size) });
        return;
      }
      const seconds = await readVideoDuration(selected);
      const durationProblem = validateCustomerClipDuration(seconds);
      if (durationProblem) {
        setFile(null);
        fail(PROBLEM_KEY[durationProblem], {});
        return;
      }
      setDuration(seconds === null ? null : Math.round(seconds));
      setFile(selected);
      setPreviewUrl(URL.createObjectURL(selected));
    },
    [fail, previewUrl],
  );

  const runUpload = useCallback(
    async (params: SignedCustomerClipUpload, blob: File) => {
      setPhase("uploading");
      setPercent(0);
      try {
        await uploadToCloudinary(params, blob, setPercent).promise;
        onDone();
      } catch {
        fail("share.errors.uploadFailed");
      }
    },
    [fail, onDone],
  );

  const onSubmit = useCallback(async () => {
    if (!file) return;
    setPhase("creating");
    setErrorKey(null);
    try {
      const params = await client.create({
        caption: caption.trim().slice(0, 150) || null,
        file_size_bytes: file.size,
        duration_s: duration ?? undefined,
      });
      setSigned(params);
      await runUpload(params, file);
    } catch (error) {
      const code = (error as { code?: string })?.code ?? "";
      if (code === "clip_cap_exceeded" || code === "customer_clip_cap_exceeded") {
        fail("share.errors.weeklyCap");
      } else if (code === "clip_cost_kill_switch" || code === "customer_clip_cost_paused") {
        fail("share.errors.paused");
      } else if (code === "rate_limited") {
        fail("share.errors.rateLimited");
      } else if (code === "consent_required" || code === "guidelines_stale") {
        fail("share.errors.consentRequired");
      } else {
        fail("share.errors.generic");
      }
    }
  }, [caption, client, duration, fail, file, runUpload]);

  const onRetry = useCallback(() => {
    if (signed && file) {
      void runUpload(signed, file);
      return;
    }
    void onSubmit();
  }, [file, onSubmit, runUpload, signed]);

  return (
    <section data-testid="customer-clip-share-upload" className="flex flex-col gap-4">
      <h2 className="text-h3 font-semibold text-text">{t("share.upload.title")}</h2>

      <div className="rounded-2 border border-border bg-bg-2 p-3 text-sm text-text">
        <h3 className="font-medium">{t("share.upload.limitsTitle")}</h3>
        <ul className="mt-2 list-disc pl-5 text-muted">
          <li>{t("share.upload.limitDuration")}</li>
          <li>{t("share.upload.limitSize")}</li>
          <li>{t("share.upload.limitFormats")}</li>
        </ul>
        <p className="mt-2 text-muted">{t("share.upload.dataCost")}</p>
      </div>

      {cameraDenied ? (
        <div
          role="alert"
          data-testid="share-camera-denied"
          className="rounded-2 border border-border bg-surface p-3"
        >
          <p className="text-sm font-medium text-text">{t("share.upload.cameraDenied")}</p>
          <p className="mt-1 text-sm text-muted">{t("share.upload.cameraDeniedBody")}</p>
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="tap mt-2 min-h-11 rounded-full border border-border bg-surface px-4 py-2 text-sm"
          >
            {t("share.upload.usePicker")}
          </button>
        </div>
      ) : null}

      <label className="flex flex-col gap-1 text-sm" htmlFor="customer-clip-file">
        {t("share.upload.chooseFile")}
        <input
          id="customer-clip-file"
          ref={fileInputRef}
          type="file"
          accept="video/mp4,video/quicktime,video/webm,video/*"
          data-testid="customer-clip-file-input"
          className="min-h-11 rounded-2 border border-border bg-surface p-2"
          onChange={(event) => {
            void onSelect(event.target.files?.[0] ?? null);
          }}
        />
      </label>

      <button
        type="button"
        data-testid="customer-clip-record"
        className="tap min-h-11 rounded-full border border-border bg-surface px-4 py-2 text-sm"
        onClick={async () => {
          const media = navigator.mediaDevices;
          if (!media?.getUserMedia) {
            setCameraDenied(true);
            return;
          }
          try {
            const stream = await media.getUserMedia({ video: true });
            for (const track of stream.getTracks()) track.stop();
            setCameraDenied(false);
            fileInputRef.current?.click();
          } catch {
            setCameraDenied(true);
          }
        }}
      >
        {t("share.upload.record")}
      </button>

      {file ? (
        <p className="text-sm text-muted" data-testid="customer-clip-selected">
          {t("share.upload.selected", { name: file.name, size: formatMb(file.size) })}
        </p>
      ) : null}

      {previewUrl ? (
        <video
          data-testid="customer-clip-preview"
          src={previewUrl}
          controls
          playsInline
          preload="metadata"
          className="max-h-64 w-full rounded-2 border border-border bg-black"
        />
      ) : null}

      <label className="flex flex-col gap-1 text-sm" htmlFor="customer-clip-caption">
        {t("share.upload.captionLabel")}
        <textarea
          id="customer-clip-caption"
          value={caption}
          maxLength={150}
          placeholder={t("share.upload.captionPlaceholder")}
          data-testid="customer-clip-caption"
          onChange={(event) => setCaption(event.target.value)}
          className="min-h-20 rounded-2 border border-border bg-surface p-2"
        />
      </label>

      {errorKey ? (
        <p role="alert" data-testid="customer-clip-upload-error" className="text-sm text-danger">
          {t(errorKey, errorValues)}
        </p>
      ) : null}

      {phase === "uploading" ? (
        <p role="status" data-testid="customer-clip-upload-progress" className="text-sm">
          {t("share.upload.uploading", { percent })}
        </p>
      ) : null}

      {phase === "failed" ? (
        <button
          type="button"
          onClick={onRetry}
          data-testid="customer-clip-upload-retry"
          className="tap min-h-11 rounded-full border border-border px-4 py-2 text-sm"
        >
          {t("share.upload.retry")}
        </button>
      ) : (
        <button
          type="button"
          onClick={() => void onSubmit()}
          disabled={!file || phase === "creating" || phase === "uploading"}
          data-testid="customer-clip-upload-submit"
          className="tap min-h-11 rounded-full bg-primary px-4 py-2 text-sm font-medium text-[var(--primary-btn-fg)] disabled:opacity-50"
        >
          {phase === "creating" ? t("share.upload.submitting") : t("share.upload.submit")}
        </button>
      )}

      <p className="sr-only" data-testid="customer-clip-max-bytes">
        {MAX_CUSTOMER_CLIP_BYTES}
      </p>
      <p className="sr-only">{guidelinesVersion}</p>
      <Link href={`/${locale}/account/clips`} className="text-sm text-primary underline">
        {t("share.back")}
      </Link>
    </section>
  );
}

const LazyUpload = dynamic(() => Promise.resolve({ default: ShareUploadPanel }), {
  ssr: false,
  loading: () => null,
});

export function ShareClipFlow({ locale }: { locale: string }) {
  const t = useTranslations("customerClips");
  const { session, loading: sessionLoading } = useSession();
  const getToken = useCallback(() => session?.access_token ?? null, [session?.access_token]);
  const client = useMemo(() => createCustomerClipsClient(getToken), [getToken]);

  const [step, setStep] = useState<Step>("loading");
  const [eligibility, setEligibility] = useState<CustomerClipEligibility | null>(null);
  const [consentBusy, setConsentBusy] = useState(false);
  const [consentError, setConsentError] = useState(false);
  const [adult, setAdult] = useState(false);
  const [guidelinesAccepted, setGuidelinesAccepted] = useState(false);

  useEffect(() => {
    if (sessionLoading) return;
    if (!session) {
      setStep("eligibility");
      setEligibility({
        eligible: false,
        guidelines_version: "1",
        checks: { signed_in: false },
        weekly_cap: 2,
        remaining_this_week: 0,
        window_days: 7,
        clips_suspended_until: null,
      });
      return;
    }
    let cancelled = false;
    client
      .eligibility()
      .then((result) => {
        if (cancelled) return;
        setEligibility(result);
        if (result.eligible) {
          setStep("upload");
        } else if (result.checks.consent_current === false) {
          setStep("consent");
        } else {
          setStep("eligibility");
        }
      })
      .catch(() => {
        if (!cancelled) {
          setEligibility(null);
          setStep("eligibility");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [client, session, sessionLoading]);

  const submitConsent = useCallback(async () => {
    if (!eligibility || !adult || !guidelinesAccepted) return;
    setConsentBusy(true);
    setConsentError(false);
    try {
      await client.consent({
        guidelines_version: eligibility.guidelines_version,
        adult_confirmed: true,
      });
      const refreshed = await client.eligibility();
      setEligibility(refreshed);
      setStep(refreshed.eligible ? "upload" : "eligibility");
    } catch {
      setConsentError(true);
    } finally {
      setConsentBusy(false);
    }
  }, [adult, client, eligibility, guidelinesAccepted]);

  if (step === "loading") {
    return (
      <p role="status" data-testid="share-clip-loading" className="text-sm text-muted">
        {t("share.loading")}
      </p>
    );
  }

  if (step === "done") {
    return (
      <section data-testid="share-clip-done" className="flex flex-col gap-3">
        <h2 className="text-h3 font-semibold text-text">{t("share.upload.doneTitle")}</h2>
        <p className="text-sm text-muted">{t("share.upload.doneBody")}</p>
        <Link
          href={`/${locale}/account/clips`}
          className="tap inline-flex min-h-11 w-fit items-center rounded-full bg-primary px-4 py-2 text-sm font-medium text-[var(--primary-btn-fg)]"
        >
          {t("share.upload.viewMine")}
        </Link>
      </section>
    );
  }

  if (step === "consent" && eligibility) {
    return (
      <section
        data-testid="share-clip-consent"
        className="flex max-w-lg flex-col gap-4 rounded-2 border border-border bg-surface p-4"
      >
        <h2 className="text-h3 font-semibold text-text">{t("share.guidelines.title")}</h2>
        <p className="text-sm text-muted">{t("share.guidelines.body")}</p>
        <p className="text-xs text-muted">
          {t("share.guidelines.version", { version: eligibility.guidelines_version })}
        </p>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            data-testid="share-consent-adult"
            checked={adult}
            onChange={(event) => setAdult(event.target.checked)}
          />
          {t("share.guidelines.adultLabel")}
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            data-testid="share-consent-guidelines"
            checked={guidelinesAccepted}
            onChange={(event) => setGuidelinesAccepted(event.target.checked)}
          />
          {t("share.guidelines.acceptLabel")}
        </label>
        {consentError ? (
          <p role="alert" className="text-sm text-danger">
            {t("share.errors.generic")}
          </p>
        ) : null}
        <button
          type="button"
          disabled={!adult || !guidelinesAccepted || consentBusy}
          data-testid="share-consent-submit"
          onClick={() => void submitConsent()}
          className="tap min-h-11 rounded-full bg-primary px-4 py-2 text-sm font-medium text-[var(--primary-btn-fg)] disabled:opacity-50"
        >
          {consentBusy ? t("share.guidelines.submitting") : t("share.guidelines.submit")}
        </button>
      </section>
    );
  }

  if (step === "eligibility") {
    return eligibility ? (
      <EligibilityPanel
        eligibility={eligibility}
        locale={locale}
        canContinue={eligibility.eligible}
        onContinue={() => setStep(eligibility.checks.consent_current ? "upload" : "consent")}
      />
    ) : (
      <p role="alert" data-testid="share-clip-eligibility-error" className="text-sm text-danger">
        {t("share.errors.generic")}
      </p>
    );
  }

  return (
    <LazyUpload
      locale={locale}
      guidelinesVersion={eligibility?.guidelines_version ?? "1"}
      onDone={() => setStep("done")}
    />
  );
}
