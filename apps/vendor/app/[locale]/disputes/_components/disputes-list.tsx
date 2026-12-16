"use client";

import { useSession } from "@vergeo/auth/use-session";
import { createApiClient } from "@vergeo/config";
import { formatLusakaDate } from "@vergeo/i18n";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { getApiBaseUrl } from "../../../../lib/api-base-url";
import { VendorEmptyState, VendorErrorState } from "../../_components/async-state";
import { ListSkeleton } from "../../_components/vendor-skeletons";
import { formatOrderCode } from "../../_lib/order-code";

type DisputeSummary = {
  id: string;
  order_id: string;
  status: string;
  created_at: string;
};

type VendorDisputesListViewProps = {
  locale?: string;
};

function statusLabel(status: string, t: (key: string) => string): string {
  const key = `disputes.detail.status.${status}`;
  try {
    return t(key);
  } catch {
    return status;
  }
}

export function VendorDisputesListView({ locale = "en" }: VendorDisputesListViewProps) {
  const t = useTranslations("vendor");
  const tR = useTranslations("vendor.requests.disputes");
  const tEmpty = useTranslations("vendor.boards.states.disputes");
  const tCommon = useTranslations("common");
  const { session } = useSession();
  const [disputes, setDisputes] = useState<DisputeSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);

  const client = useMemo(
    () =>
      createApiClient({
        baseUrl: getApiBaseUrl(),
        getToken: () => session?.access_token ?? null,
      }),
    [session?.access_token],
  );

  const load = useCallback(async () => {
    if (!session?.access_token) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setLoadFailed(false);
    try {
      const rows = await client.request<DisputeSummary[]>("/disputes/vendor/mine");
      setDisputes(rows);
    } catch {
      setDisputes([]);
      setLoadFailed(true);
    } finally {
      setLoading(false);
    }
  }, [client, session?.access_token]);

  useEffect(() => {
    void load();
  }, [load, reloadKey]);

  if (loading) {
    return (
      <div className="space-y-4">
        <header>
          <h1 className="font-display text-h2 text-display-ink">{t("disputes.list.title")}</h1>
        </header>
        <ListSkeleton label={t("disputes.list.title")} rows={2} />
      </div>
    );
  }

  if (loadFailed) {
    return (
      <VendorErrorState
        title={tEmpty("errorTitle")}
        body={tEmpty("errorBody")}
        retryLabel={tCommon("common.retry")}
        onRetry={() => setReloadKey((value) => value + 1)}
        data-testid="disputes-error-state"
      />
    );
  }

  return (
    <section className="space-y-4">
      <header>
        <h1 className="font-display text-h2 text-display-ink">{t("disputes.list.title")}</h1>
      </header>

      {disputes.length === 0 ? (
        <VendorEmptyState
          illustration="no-results"
          title={tEmpty("emptyTitle")}
          body={tEmpty("emptyBody")}
          data-testid="disputes-empty-state"
        />
      ) : (
        <ul className="space-y-2">
          {disputes.map((dispute) => (
            <li key={dispute.id}>
              <Link
                href={`/${locale}/disputes/${dispute.id}`}
                className="flex min-h-11 flex-col justify-center rounded border border-border bg-surface px-4 py-3"
              >
                <span className="text-sm font-medium text-display-ink">
                  {t("disputes.list.order", {
                    orderId: formatOrderCode(dispute.order_id),
                  })}
                </span>
                <span className="text-sm text-text-2">
                  {tR("opened", {
                    date: formatLusakaDate(new Date(dispute.created_at), locale),
                  })}
                </span>
                <span className="text-sm text-text-2">
                  {t("disputes.list.status", {
                    status: statusLabel(dispute.status, t),
                  })}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
