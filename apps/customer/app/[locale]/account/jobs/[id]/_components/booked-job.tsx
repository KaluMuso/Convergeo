"use client";

import { ApiError, createApiClient } from "@vergeo/config";
import { Badge, type BadgeVariant } from "@vergeo/ui/src/badge";
import { Button } from "@vergeo/ui/src/button";
import { FormField } from "@vergeo/ui/src/form-field";
import { LinkButton } from "@vergeo/ui/src/link-button";
import { Select } from "@vergeo/ui/src/select";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { getApiBaseUrl } from "../../../../../../lib/api-base-url";

export type BookingStage = "unpaid" | "to_do" | "to_confirm" | "completed";

export type JobBooking = {
  stage: BookingStage;
  since: string;
  provider_name: string;
  /** Sent by the API only while the job is paid for and not finished. */
  provider_phone: string | null;
  address: { landmark: string; area: string | null } | null;
};

type SavedAddress = { id: string; label: string | null; landmark: string };

const STAGE_BADGE: Record<BookingStage, BadgeVariant> = {
  unpaid: "selling_fast",
  to_do: "new",
  to_confirm: "public",
  completed: "free",
};

type BookedJobProps = {
  locale: string;
  jobId: string;
  accessToken: string;
};

/** Who is coming, how to reach them, and where the work is. */
export function BookedJob({ locale, jobId, accessToken }: BookedJobProps) {
  const t = useTranslations("services.booked");
  const client = useMemo(
    () => createApiClient({ baseUrl: getApiBaseUrl(), getToken: () => accessToken }),
    [accessToken],
  );
  const [booking, setBooking] = useState<JobBooking | null>(null);
  const [failed, setFailed] = useState(false);

  const load = useCallback(async () => {
    setFailed(false);
    try {
      setBooking(await client.request<JobBooking>(`/jobs/${jobId}/booking`));
    } catch (err) {
      // 404: the booking was cancelled, so there is nothing to show here.
      setFailed(!(err instanceof ApiError && err.status === 404));
      setBooking(null);
    }
  }, [client, jobId]);

  useEffect(() => {
    void load();
  }, [load]);

  if (failed) {
    return (
      <div className="space-y-2 rounded border border-border bg-surface p-4" role="alert">
        <p className="text-sm text-danger">{t("errors.loadFailed")}</p>
        <Button
          type="button"
          variant="secondary"
          loadingLabel={t("retry")}
          onClick={() => void load()}
        >
          {t("retry")}
        </Button>
      </div>
    );
  }
  if (!booking) return null;

  const { stage, provider_name: name, provider_phone: phone } = booking;
  const running = stage === "to_do" || stage === "to_confirm";

  return (
    <section
      className="space-y-4 rounded border border-border bg-surface p-4"
      aria-labelledby="booked-job-title"
      data-stage={stage}
    >
      <header className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <h3 id="booked-job-title" className="font-display text-h3 text-display-ink">
            {t("title")}
          </h3>
          <Badge variant={STAGE_BADGE[stage]} label={t(`stage.${stage}`)} />
        </div>
        <p className="text-sm text-text-2">{t(`next.${stage}`, { name })}</p>
      </header>

      {running && phone ? (
        <LinkButton href={`tel:${phone}`} variant="secondary" className="min-h-12 w-full sm:w-auto">
          {t("call", { name, phone })}
        </LinkButton>
      ) : null}
      {running && !phone ? <p className="text-sm text-text-2">{t("noPhone", { name })}</p> : null}

      {running ? (
        <JobAddress
          locale={locale}
          jobId={jobId}
          client={client}
          booking={booking}
          onSaved={setBooking}
        />
      ) : null}
    </section>
  );
}

function JobAddress({
  locale,
  jobId,
  client,
  booking,
  onSaved,
}: {
  locale: string;
  jobId: string;
  client: ReturnType<typeof createApiClient>;
  booking: JobBooking;
  onSaved: (booking: JobBooking) => void;
}) {
  const t = useTranslations("services.booked");
  const [editing, setEditing] = useState(booking.address === null);
  const [saved, setSaved] = useState<SavedAddress[] | null>(null);
  const [choice, setChoice] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<"loadFailed" | "addressFailed" | null>(null);

  useEffect(() => {
    if (!editing) return;
    let current = true;
    client
      .request<SavedAddress[]>("/account/addresses")
      .then((items) => {
        if (!current) return;
        setSaved(items);
        const only = items.length === 1 ? items[0] : undefined;
        if (only) setChoice(only.id);
      })
      .catch(() => {
        if (current) setError("loadFailed");
      });
    return () => {
      current = false;
    };
  }, [client, editing]);

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      onSaved(
        await client.request<JobBooking>(`/jobs/${jobId}/address`, {
          method: "PUT",
          body: JSON.stringify({ address_id: choice }),
        }),
      );
      setEditing(false);
    } catch {
      setError("addressFailed");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-3 border-t border-border pt-4">
      <div className="space-y-1">
        <h4 className="text-sm font-semibold text-display-ink">{t("address.title")}</h4>
        <p className="text-xs text-text-2">
          {t("address.privacy", { name: booking.provider_name })}
        </p>
      </div>

      {booking.address ? (
        <p className="break-words text-sm text-text">
          {[booking.address.landmark, booking.address.area].filter(Boolean).join(", ")}
        </p>
      ) : null}

      {error ? (
        <p className="text-sm text-danger" role="alert">
          {t(`errors.${error}`)}
        </p>
      ) : null}

      {!editing ? (
        <Button
          type="button"
          variant="secondary"
          loadingLabel={t("address.change")}
          onClick={() => setEditing(true)}
        >
          {t("address.change")}
        </Button>
      ) : saved && saved.length > 0 ? (
        <>
          <FormField id="job-address" label={t("address.label")}>
            <Select value={choice} onChange={(event) => setChoice(event.target.value)}>
              <option value="" disabled>
                {t("address.placeholder")}
              </option>
              {saved.map((item) => (
                <option key={item.id} value={item.id}>
                  {[item.label, item.landmark].filter(Boolean).join(": ")}
                </option>
              ))}
            </Select>
          </FormField>
          <Button
            type="button"
            className="min-h-12 w-full sm:w-auto"
            loading={saving}
            loadingLabel={t("address.saving")}
            disabled={saving || !choice}
            onClick={() => void save()}
          >
            {t("address.save")}
          </Button>
        </>
      ) : saved ? (
        <p className="text-sm text-text-2">{t("address.none")}</p>
      ) : null}

      {editing ? (
        <Link
          href={`/${locale}/account/addresses`}
          className="inline-flex min-h-11 items-center text-sm font-medium text-primary underline"
        >
          {t("address.add")}
        </Link>
      ) : null}
    </div>
  );
}
