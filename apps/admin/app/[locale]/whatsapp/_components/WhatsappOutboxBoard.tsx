"use client";

import { useTranslations } from "next-intl";
import { useCallback, useState } from "react";

import { AdminLoadFailure } from "../../_components/AdminLoadFailure";
import { resolveQueueLoadFailure } from "../../_components/queue-load-failure";
import { EmptyBlock, LoadingBlock } from "../../_components/StateBlocks";

import { fetchOrderOutbox, type WhatsappOutboxRow } from "./api";

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function WhatsappOutboxBoard() {
  const t = useTranslations("admin.whatsapp");
  const [orderId, setOrderId] = useState("");
  const [rows, setRows] = useState<WhatsappOutboxRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [permissionDenied, setPermissionDenied] = useState(false);
  const [invalid, setInvalid] = useState(false);

  const load = useCallback(async () => {
    const trimmed = orderId.trim();
    if (!UUID_PATTERN.test(trimmed)) {
      setInvalid(true);
      setRows(null);
      setError(null);
      return;
    }
    setInvalid(false);
    setError(null);
    setRows(null);
    try {
      setRows(await fetchOrderOutbox(trimmed));
    } catch (err) {
      const failure = resolveQueueLoadFailure(err);
      setPermissionDenied(failure.permissionDenied);
      setError(t(failure.messageKey));
    }
  }, [orderId, t]);

  return (
    <div className="space-y-3">
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          void load();
        }}
      >
        <label className="flex min-w-[16rem] flex-1 flex-col gap-1 text-xs text-text-2">
          {t("orderId")}
          <input
            className="min-h-11 rounded-md border border-border bg-surface px-2 font-mono text-sm text-text"
            value={orderId}
            maxLength={36}
            placeholder={t("orderIdPlaceholder")}
            onChange={(event) => setOrderId(event.target.value)}
            data-testid="whatsapp-outbox-order-id"
          />
        </label>
        <button
          type="submit"
          className="min-h-11 rounded-md border border-border px-3 text-sm text-text"
        >
          {t("searchAction")}
        </button>
      </form>
      {invalid ? (
        <p className="text-sm text-danger" role="alert">
          {t("invalidOrderId")}
        </p>
      ) : null}
      {error ? (
        <AdminLoadFailure
          permissionDenied={permissionDenied}
          message={error}
          retryLabel={t("retry")}
          onRetry={() => void load()}
        />
      ) : rows === null ? (
        invalid ? null : (
          <p className="text-sm text-text-2">{t("hint")}</p>
        )
      ) : rows.length === 0 ? (
        <EmptyBlock title={t("emptyTitle")} body={t("emptyBody")} />
      ) : (
        <div className="overflow-x-auto rounded-md border border-border bg-surface">
          <table className="min-w-full border-collapse text-left text-sm">
            <thead className="border-b border-border text-xs uppercase tracking-wide text-text-3">
              <tr>
                <th className="px-3 py-2 font-medium">{t("columns.channel")}</th>
                <th className="px-3 py-2 font-medium">{t("columns.status")}</th>
                <th className="px-3 py-2 font-medium">{t("columns.template")}</th>
                <th className="px-3 py-2 font-medium">{t("columns.delivery")}</th>
                <th className="px-3 py-2 font-medium">{t("columns.error")}</th>
                <th className="px-3 py-2 font-medium">{t("columns.attempts")}</th>
                <th className="px-3 py-2 font-medium">{t("columns.created")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {rows.map((row) => (
                <tr key={row.id} data-testid={`outbox-row-${row.id}`}>
                  <td className="px-3 py-2 font-mono text-text">{row.channel}</td>
                  <td className="px-3 py-2 text-text">{row.status}</td>
                  <td className="px-3 py-2 font-mono text-text-2">{row.template ?? "—"}</td>
                  <td className="px-3 py-2 text-text-2">{row.delivery_status ?? "—"}</td>
                  <td className="px-3 py-2 text-text-2">{row.error_reason ?? "—"}</td>
                  <td className="px-3 py-2 text-text-2">{row.attempts}</td>
                  <td className="px-3 py-2 font-mono text-xs text-text-3">
                    {new Date(row.created_at).toLocaleString()}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
