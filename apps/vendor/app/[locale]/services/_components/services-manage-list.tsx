"use client";

import { useSession } from "@vergeo/auth/use-session";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { VendorEmptyState, VendorErrorState } from "../../_components/async-state";
import { useBusinessType } from "../../_components/business-type-context";
import { ListSkeleton } from "../../_components/vendor-skeletons";
import { createServicesClient, type ServiceSummary } from "../_lib/services-client";
import { Badge } from "../_lib/ui";

type ServicesManageListProps = {
  locale: string;
};

function statusBadgeVariant(
  status: ServiceSummary["status"],
): "new" | "free" | "sold_out" | "public" {
  if (status === "active") {
    return "free";
  }
  if (status === "draft") {
    return "new";
  }
  return "sold_out";
}

export function ServicesManageList({ locale }: ServicesManageListProps) {
  const ts = useTranslations("services");
  const tEmpty = useTranslations("services.vendor.boards.states.list");
  const businessType = useBusinessType();
  const tCommon = useTranslations("common");
  const tSignIn = useTranslations("vendor.profile.actions");
  const { session, loading: sessionLoading } = useSession();
  const [items, setItems] = useState<ServiceSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);

  const getToken = useCallback(() => session?.access_token ?? null, [session?.access_token]);
  const servicesClient = useMemo(() => createServicesClient(getToken), [getToken]);

  useEffect(() => {
    if (sessionLoading) {
      return;
    }
    if (!session) {
      setLoading(false);
      return;
    }

    let cancelled = false;
    setLoading(true);
    setLoadFailed(false);
    servicesClient
      .listServices()
      .then((response) => {
        if (!cancelled) {
          setItems(response.items);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setItems([]);
          setLoadFailed(true);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [reloadKey, servicesClient, session, sessionLoading]);

  if (sessionLoading || loading) {
    return <ListSkeleton label={ts("vendor.list.loading")} rows={2} />;
  }

  if (!session) {
    return (
      <VendorErrorState
        title={ts("vendor.errors.authRequired")}
        action={
          <Link
            className="press-scale inline-flex min-h-11 items-center justify-center rounded-xl bg-primary px-4 text-sm font-semibold text-[var(--primary-btn-fg)]"
            href={`/${locale}/login`}
            data-testid="services-sign-in"
          >
            {tSignIn("signIn")}
          </Link>
        }
        data-testid="services-auth-error-state"
      />
    );
  }

  if (loadFailed) {
    return (
      <VendorErrorState
        title={tEmpty("errorTitle")}
        body={tEmpty("errorBody")}
        retryLabel={tCommon("common.retry")}
        onRetry={() => setReloadKey((value) => value + 1)}
        data-testid="services-error-state"
      />
    );
  }

  const createServiceHref = `/${locale}/services/new`;
  const createServiceCta = (
    <Link
      href={createServiceHref}
      className="press-scale inline-flex min-h-11 w-full items-center justify-center rounded-xl bg-primary px-4 text-sm font-semibold text-[var(--primary-btn-fg)] sm:w-auto"
    >
      {tEmpty("emptyCta")}
    </Link>
  );

  return (
    <div className="flex flex-col gap-4">
      <header className="space-y-2">
        <p className="text-xs uppercase tracking-wide text-text-2">{ts("vendor.eyebrow")}</p>
        <div className="flex items-start justify-between gap-3">
          <div>
            <h1 className="text-xl font-semibold text-text">{ts("vendor.list.title")}</h1>
            <p className="text-sm text-text-2">{ts("vendor.list.intro")}</p>
          </div>
          <Link
            href={`/${locale}/services/new`}
            className="inline-flex min-h-11 items-center rounded-md bg-primary px-3 text-sm font-medium text-surface"
          >
            {ts("vendor.list.createCta")}
          </Link>
        </div>
      </header>

      {items.length === 0 ? (
        <VendorEmptyState
          illustration="no-results"
          title={tEmpty(businessType ? `emptyByType.${businessType}.title` : "emptyTitle")}
          body={tEmpty(businessType ? `emptyByType.${businessType}.body` : "emptyBody")}
          action={createServiceCta}
          data-testid="services-empty-state"
        />
      ) : (
        <ul className="space-y-3">
          {items.map((service) => (
            <li key={service.id} className="rounded-lg border border-border p-3">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0 space-y-1">
                  <p className="truncate font-medium text-text">{service.title}</p>
                  <p className="text-xs text-text-2">
                    {service.service_area ?? ts("vendor.list.noArea")}
                    {` · ${ts(`categories.${service.category}`)}`}
                  </p>
                </div>
                <Badge
                  variant={statusBadgeVariant(service.status)}
                  label={ts(`vendor.status.${service.status}`)}
                />
              </div>
              <Link
                href={`/${locale}/services/${service.id}/edit`}
                className="mt-3 inline-flex min-h-11 w-full items-center justify-center rounded-md border border-border px-4 text-sm font-medium"
              >
                {ts("vendor.list.editCta")}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
