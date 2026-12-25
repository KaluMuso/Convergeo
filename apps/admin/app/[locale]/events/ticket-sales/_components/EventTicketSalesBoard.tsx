"use client";

import { formatK } from "@vergeo/i18n";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { Skeleton } from "@vergeo/ui/src/skeleton";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { rolesApi } from "../../../../../lib/roles-api";
import { classifyAdminRequestError } from "../../../_components/admin-request";
import { AdminLoadFailure } from "../../../_components/AdminLoadFailure";

type Tier = {
  ticket_type_id: string;
  tier_name: string;
  price_ngwee: number;
  kind: string;
  sold: number;
};
type EventRow = {
  event_id: string;
  title: string;
  status: string;
  tiers: Tier[];
  tickets_sold: number;
};

export function EventTicketSalesBoard({ locale }: { locale: string }) {
  const t = useTranslations("admin.boards.views.eventTicketSales");
  const [events, setEvents] = useState<EventRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [permissionDenied, setPermissionDenied] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    setPermissionDenied(false);
    try {
      const payload = await rolesApi.request<{ events: EventRow[] }>(
        "/admin/boards/event-ticket-sales",
      );
      setEvents(payload.events ?? []);
    } catch (err) {
      const classified = classifyAdminRequestError(err);
      setPermissionDenied(classified.kind === "permission");
      setError(classified.kind === "permission" ? t("permissionDenied") : t("error"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading) return <Skeleton height="8rem" />;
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
  if (events.length === 0) return <EmptyState title={t("empty")} />;

  return (
    <ul className="space-y-4" data-testid="event-ticket-sales-board">
      {events.map((event) => (
        <li key={event.event_id} className="rounded-lg border border-border bg-surface p-4">
          <header className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="text-sm font-semibold text-text">{event.title}</h2>
            <span className="text-xs text-muted">
              {t("totalSold", { count: event.tickets_sold })}
            </span>
          </header>
          <ul className="space-y-2">
            {event.tiers.map((tier) => (
              <li
                key={tier.ticket_type_id}
                className="flex flex-wrap items-center justify-between gap-2 text-sm"
              >
                <span>
                  {tier.tier_name} <span className="text-muted">({tier.kind})</span>
                </span>
                <span className="font-mono">
                  {formatK(tier.price_ngwee, { locale })} · {t("tierSold", { sold: tier.sold })}
                </span>
              </li>
            ))}
          </ul>
        </li>
      ))}
    </ul>
  );
}
