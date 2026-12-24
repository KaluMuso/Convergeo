"use client";

import { EmptyState } from "@vergeo/ui/src/empty-state";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";

import { AdminListLoading } from "../../_components/admin-list-kit/AdminListLoading";
import { AdminListToolbar } from "../../_components/admin-list-kit/AdminListToolbar";
import { readAdminListUrl, replaceAdminListUrl } from "../../_components/admin-list-kit/url-state";

import { type ContextCard, supportApi } from "./api";
import { ContextCardView } from "./ContextCard";
import { InteractionLog } from "./InteractionLog";
import { ReplyComposer } from "./ReplyComposer";

type SupportInboxProps = {
  locale: string;
};

export function SupportInbox({ locale }: SupportInboxProps) {
  const t = useTranslations("admin.support");
  const tKit = useTranslations("admin.listKit.toolbar");
  const tEmpty = useTranslations("admin.boards.states.support");
  const [query, setQuery] = useState("");
  const [matches, setMatches] = useState<ContextCard[]>([]);
  const [selected, setSelected] = useState<ContextCard | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [searched, setSearched] = useState(false);
  const [logRefreshKey, setLogRefreshKey] = useState(0);
  const initialised = useRef(false);

  const runLookup = async (value = query) => {
    const trimmed = value.trim();
    if (!trimmed) {
      setError(t("lookup.needQuery"));
      return;
    }
    setLoading(true);
    setError(null);
    setSearched(true);
    replaceAdminListUrl({
      q: trimmed,
      status: "",
      dateFrom: "",
      dateTo: "",
      sort: "",
      sortDir: "asc",
    });
    try {
      const data = await supportApi.request<{ matches: ContextCard[] }>(
        `/admin/support/lookup?q=${encodeURIComponent(trimmed)}`,
      );
      setMatches(data.matches);
      setSelected(data.matches[0] ?? null);
    } catch {
      setError(t("lookup.error"));
      setMatches([]);
      setSelected(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (initialised.current) return;
    initialised.current = true;
    const fromUrl = readAdminListUrl(window.location.search);
    if (!fromUrl.q.trim()) return;
    setQuery(fromUrl.q);
    void runLookup(fromUrl.q);
  }, []);

  const handleSent = () => {
    setLogRefreshKey((value) => value + 1);
  };

  return (
    <div className="space-y-6">
      <AdminListToolbar
        searchLabel={t("lookup.label")}
        searchPlaceholder={t("lookup.placeholder")}
        searchValue={query}
        onSearchChange={setQuery}
        submitLabel={loading ? t("lookup.searching") : t("lookup.submit")}
        busy={loading}
        onSubmit={() => void runLookup()}
        onReset={() => {
          setQuery("");
          setMatches([]);
          setSelected(null);
          setSearched(false);
          setError(null);
          replaceAdminListUrl({
            q: "",
            status: "",
            dateFrom: "",
            dateTo: "",
            sort: "",
            sortDir: "asc",
          });
        }}
        resetLabel={tKit("reset")}
      />

      {error ? <p className="text-sm text-danger">{error}</p> : null}

      {loading ? (
        <AdminListLoading label={t("lookup.searching")} testId="support-inbox-loading" />
      ) : null}

      {searched && !loading && matches.length === 0 && !error ? (
        <EmptyState
          data-testid="support-inbox-empty"
          title={tEmpty("emptyTitle")}
          body={tEmpty("emptyBody")}
        />
      ) : null}

      {matches.length > 1 ? (
        <div className="space-y-2">
          <p className="text-sm font-medium text-text">{t("lookup.multiple")}</p>
          <div className="flex flex-wrap gap-2">
            {matches.map((match) => (
              <button
                key={match.customer.id}
                type="button"
                className={`inline-flex min-h-11 items-center rounded-md border px-3 text-sm ${
                  selected?.customer.id === match.customer.id
                    ? "border-primary bg-primary-tint text-primary"
                    : "border-border text-text"
                }`}
                onClick={() => setSelected(match)}
              >
                {match.customer.display_name ?? match.customer.phone ?? match.customer.id}
              </button>
            ))}
          </div>
        </div>
      ) : null}

      {selected ? (
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="space-y-6">
            <ContextCardView card={selected} locale={locale} />
            <ReplyComposer
              customerId={selected.customer.id}
              orderId={selected.orders[0]?.id ?? null}
              onSent={handleSent}
            />
          </div>
          <InteractionLog
            customerId={selected.customer.id}
            refreshKey={logRefreshKey}
            locale={locale}
          />
        </div>
      ) : null}
    </div>
  );
}
