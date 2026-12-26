"use client";

import { ApiError } from "@vergeo/config";
import { formatLusakaDate } from "@vergeo/i18n";
import { EmptyState } from "@vergeo/ui/src/empty-state";
import { Skeleton } from "@vergeo/ui/src/skeleton";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useRef, useState } from "react";

import { rolesApi } from "../../../../../lib/roles-api";
import { classifyAdminRequestError } from "../../../_components/admin-request";
import { AdminLoadFailure } from "../../../_components/AdminLoadFailure";

import { ShopNumber, type Shop } from "./ShopNumber";

type ShopList = { shops: Shop[]; more: boolean };

const BUTTON =
  "inline-flex min-h-11 items-center rounded-md border border-border px-3 text-sm disabled:opacity-60";
const KNOWN = ["whatsapp_number_mismatch", "whatsapp_number_taken", "not_found"];

/** Which shops may use the WhatsApp menu, and with which number. */
export function WhatsAppShops({ locale }: { locale: string }) {
  const t = useTranslations("admin.support.whatsappShops");
  const [list, setList] = useState<ShopList | null>(null);
  const [failure, setFailure] = useState<"permission" | "other" | null>(null);
  const [typed, setTyped] = useState("");
  const [view, setView] = useState({ q: "", page: 1 });
  const [reloads, setReloads] = useState(0);
  const [done, setDone] = useState<string | null>(null);
  const newest = useRef(0);

  const load = useCallback(async () => {
    const mine = ++newest.current;
    setFailure(null);
    try {
      const query = new URLSearchParams({ q: view.q, page: String(view.page) });
      const loaded = await rolesApi.request<ShopList>(`/admin/whatsapp-shops?${query}`);
      if (mine === newest.current) setList(loaded);
    } catch (err) {
      if (mine !== newest.current) return;
      setFailure(classifyAdminRequestError(err).kind === "permission" ? "permission" : "other");
    }
  }, [view]);

  // A change asks for a reload of whatever is on screen by then, not of the page it began on.
  useEffect(() => {
    void load();
  }, [load, reloads]);

  /** Returns the message to show, or null when it worked. */
  const change = async (shop: Shop, phone: string | null): Promise<string | null> => {
    setDone(null);
    try {
      await rolesApi.request(`/admin/vendors/${shop.vendor_id}/whatsapp-number`, {
        method: phone === null ? "DELETE" : "PUT",
        ...(phone === null ? {} : { body: JSON.stringify({ phone }) }),
      });
      setDone(t(phone === null ? "removed" : "saved", { shop: shop.name }));
      setReloads((count) => count + 1);
      return null;
    } catch (err) {
      const code = err instanceof ApiError && KNOWN.includes(err.code) ? err.code : "generic";
      if (code === "not_found") setReloads((count) => count + 1);
      if (classifyAdminRequestError(err).kind === "permission") return t("permissionDenied");
      return t(`errors.${code}`);
    }
  };

  const show = (next: { q: string; page: number }) => {
    setDone(null);
    setList(null);
    setView(next);
  };

  if (failure) {
    return (
      <AdminLoadFailure
        permissionDenied={failure === "permission"}
        message={failure === "permission" ? t("permissionDenied") : t("errors.load")}
        retryLabel={t("retry")}
        onRetry={() => void load()}
      />
    );
  }

  return (
    <div className="space-y-4">
      <form
        className="flex flex-wrap items-end gap-2"
        role="search"
        onSubmit={(event) => {
          event.preventDefault();
          show({ q: typed.trim(), page: 1 });
        }}
      >
        <label className="min-w-0 flex-1 space-y-1 text-sm">
          <span className="text-muted">{t("search")}</span>
          <input
            className="min-h-11 w-full rounded-md border border-border bg-surface px-3 text-text"
            maxLength={80}
            value={typed}
            onChange={(event) => setTyped(event.target.value)}
          />
        </label>
        <button type="submit" className={BUTTON}>
          {t("searchButton")}
        </button>
      </form>
      <p className="text-sm text-success" role="status">
        {done}
      </p>
      {list === null ? (
        <Skeleton height="8rem" />
      ) : list.shops.length === 0 ? (
        <EmptyState title={t("empty")} />
      ) : (
        <ul className="divide-y divide-border rounded-lg border border-border bg-surface">
          {list.shops.map((shop) => (
            <ShopNumber
              key={shop.vendor_id}
              shop={shop}
              since={shop.bound_at ? formatLusakaDate(new Date(shop.bound_at), locale) : ""}
              onChange={change}
            />
          ))}
        </ul>
      )}
      {list && (view.page > 1 || list.more) ? (
        <div className="flex justify-between gap-2">
          <button
            type="button"
            className={BUTTON}
            disabled={view.page === 1}
            onClick={() => show({ ...view, page: view.page - 1 })}
          >
            {t("previous")}
          </button>
          <button
            type="button"
            className={BUTTON}
            disabled={!list.more}
            onClick={() => show({ ...view, page: view.page + 1 })}
          >
            {t("next")}
          </button>
        </div>
      ) : null}
    </div>
  );
}
