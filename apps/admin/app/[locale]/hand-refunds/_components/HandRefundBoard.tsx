"use client";

import { Skeleton } from "@vergeo/ui/src/skeleton";
import { notify } from "@vergeo/ui/src/toast";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { AdminLoadFailure } from "../../_components/AdminLoadFailure";
import { resolveQueueLoadFailure } from "../../_components/queue-load-failure";
import { EmptyBlock } from "../../_components/StateBlocks";

import { type HandRefundItem, handRefundsApi } from "./api";
import { HandRefundCard } from "./HandRefundCard";

export function HandRefundBoard() {
  const t = useTranslations("admin.handRefunds");
  const [items, setItems] = useState<HandRefundItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [permissionDenied, setPermissionDenied] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setPermissionDenied(false);
    try {
      setItems(await handRefundsApi.request<HandRefundItem[]>("/admin/returns/hand-refunds"));
    } catch (err) {
      const failure = resolveQueueLoadFailure(err);
      setPermissionDenied(failure.permissionDenied);
      setError(t(failure.messageKey));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading) {
    return (
      <div className="space-y-3" data-testid="hand-refunds-loading" aria-busy="true">
        <p className="sr-only">{t("loading")}</p>
        <Skeleton height="6rem" />
        <Skeleton height="6rem" />
      </div>
    );
  }

  if (error) {
    return (
      <AdminLoadFailure
        permissionDenied={permissionDenied}
        message={error}
        retryLabel={t("retry")}
        onRetry={() => void load()}
      />
    );
  }

  if (items.length === 0) {
    return <EmptyBlock title={t("emptyTitle")} body={t("empty")} />;
  }

  return (
    <ul className="space-y-3" data-testid="hand-refund-list">
      {items.map((item) => (
        <li key={item.id}>
          <HandRefundCard
            item={item}
            onRecorded={(id) => {
              setItems((current) => current.filter((row) => row.id !== id));
              notify.success(t("recorded"));
            }}
          />
        </li>
      ))}
    </ul>
  );
}
