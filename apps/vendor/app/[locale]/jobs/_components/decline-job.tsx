"use client";

import { type createApiClient } from "@vergeo/config";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { Button, FormField, Textarea } from "../../listings/new/_lib/ui";

type DeclineJobProps = {
  orderId: string;
  paid: boolean;
  client: ReturnType<typeof createApiClient>;
  onDeclined: () => void;
};

/** Lets the provider say they can't do a booked job. The API cancels it and starts any refund. */
export function DeclineJob({ orderId, paid, client, onDeclined }: DeclineJobProps) {
  const t = useTranslations("vendor.jobs.booked.decline");
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<"needReason" | "failed" | null>(null);

  const decline = async () => {
    if (!reason.trim()) {
      setError("needReason");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await client.request(`/vendor/orders/${orderId}/reject`, {
        method: "POST",
        body: JSON.stringify({ reason: reason.trim() }),
      });
      onDeclined();
    } catch {
      setError("failed");
    } finally {
      setBusy(false);
    }
  };

  if (!open) {
    return (
      <Button type="button" variant="secondary" loadingLabel="" onClick={() => setOpen(true)}>
        {t("open")}
      </Button>
    );
  }

  return (
    <div className="space-y-3 border-t border-border pt-3" data-testid="job-decline">
      <p className="text-sm text-text-2">{t(paid ? "promptPaid" : "promptUnpaid")}</p>
      <FormField
        id="job-decline-reason"
        label={t("reason")}
        errorMessage={error === "needReason" ? t("needReason") : undefined}
      >
        <Textarea
          rows={3}
          maxLength={500}
          value={reason}
          onChange={(event) => setReason(event.target.value)}
        />
      </FormField>
      {error === "failed" ? (
        <p className="text-sm text-danger" role="alert">
          {t("failed")}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button
          type="button"
          variant="destructive"
          loading={busy}
          loadingLabel={t("sending")}
          disabled={busy}
          onClick={() => void decline()}
        >
          {t("confirm")}
        </Button>
        <Button
          type="button"
          variant="secondary"
          loadingLabel=""
          disabled={busy}
          onClick={() => setOpen(false)}
        >
          {t("keep")}
        </Button>
      </div>
    </div>
  );
}
