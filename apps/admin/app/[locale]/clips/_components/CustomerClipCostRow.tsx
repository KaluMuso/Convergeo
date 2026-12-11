"use client";

import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { formatUsdMicros, spendPercent } from "./cost";
import { adminCustomerClipsApi, type CustomerClipCostSummary } from "./customer-clip-api";

/**
 * Monthly shopper-clip spend vs `clip_customer_monthly_cap_usd` (default $3).
 * Shown on the vendor clip analytics page as a separate guard from vendor spend.
 */
export function CustomerClipCostRow({ enabled }: { enabled: boolean }) {
  const t = useTranslations("admin.clips.analytics.customerCost");
  const tRoot = useTranslations("admin.clips");
  const [data, setData] = useState<CustomerClipCostSummary | null>(null);
  const [loading, setLoading] = useState(enabled);
  const [error, setError] = useState(false);

  const load = useCallback(async () => {
    if (!enabled) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(false);
    try {
      setData(await adminCustomerClipsApi.costSummary());
    } catch {
      setData(null);
      setError(true);
    } finally {
      setLoading(false);
    }
  }, [enabled]);

  useEffect(() => {
    void load();
  }, [load]);

  if (!enabled) {
    return null;
  }

  if (loading) {
    return (
      <p className="text-sm text-muted" data-testid="customer-clip-cost-loading">
        {tRoot("loading")}
      </p>
    );
  }

  if (error || !data) {
    return (
      <div
        className="flex flex-col gap-2 rounded-2 border border-border bg-surface p-4"
        data-testid="customer-clip-cost"
      >
        <p role="alert" className="text-sm text-danger" data-testid="customer-clip-cost-error">
          {t("error")}
        </p>
      </div>
    );
  }

  const percent = spendPercent(data.spend_usd_micros, data.cap_usd_micros);

  return (
    <div
      className="flex flex-col gap-2 rounded-2 border border-border bg-surface p-4"
      data-testid="customer-clip-cost"
    >
      <h2 className="text-sm font-medium text-text">{t("title")}</h2>
      <p className="text-sm text-muted">{t("intro")}</p>
      <p className="text-h2 text-text" data-testid="customer-clip-cost-spend">
        {t("spendOfCap", {
          spend: formatUsdMicros(data.spend_usd_micros),
          cap: formatUsdMicros(data.cap_usd_micros),
        })}
      </p>
      <p className="text-sm text-muted">
        {t("headroom", { amount: formatUsdMicros(data.headroom_usd_micros) })} ·{" "}
        {t("percentUsed", { percent })}
      </p>
      {data.uploads_paused ? (
        <p role="alert" className="text-sm text-danger" data-testid="customer-clip-cost-paused">
          {t("paused")}
        </p>
      ) : (
        <p className="text-sm text-success" data-testid="customer-clip-cost-active">
          {t("uploadsActive")}
        </p>
      )}
    </div>
  );
}
