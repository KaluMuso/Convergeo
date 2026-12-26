"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";

import { adminPrimaryButtonClass } from "../../../_components/admin-primary-button";

export type Shop = {
  vendor_id: string;
  name: string;
  open: boolean;
  owner_phone_last4: string | null;
  bound: boolean;
  phone_last4: string | null;
  bound_at: string | null;
  matches_owner: boolean;
};

type ShopNumberProps = {
  shop: Shop;
  since: string;
  onChange: (shop: Shop, phone: string | null) => Promise<string | null>;
};

const BUTTON =
  "inline-flex min-h-11 items-center rounded-md border border-border px-3 text-sm disabled:opacity-60";

/** One shop: its number, and the way to connect or disconnect it. */
export function ShopNumber({ shop, since, onChange }: ShopNumberProps) {
  const t = useTranslations("admin.support.whatsappShops");
  const [open, setOpen] = useState<"connect" | "remove" | null>(null);
  const [phone, setPhone] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const working = shop.open && shop.bound && shop.matches_owner;

  const toggle = (next: "connect" | "remove" | null) => {
    setError(null);
    setPhone("");
    setOpen(next);
  };

  const send = async (number: string | null) => {
    setBusy(true);
    setError(null);
    const problem = await onChange(shop, number);
    setBusy(false);
    if (problem) setError(problem);
    else toggle(null);
  };

  const last4 = shop.phone_last4 ?? "";
  const state = working
    ? t("connected", { last4, date: since })
    : shop.bound && !shop.open
      ? t("closedConnected", { last4 })
      : shop.bound
        ? t("changed", { last4 })
        : t("notConnected");

  return (
    <li className="space-y-3 p-4 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1 basis-56 space-y-1">
          <p className="break-words font-medium text-text">{shop.name}</p>
          <p className={working ? "text-success" : shop.bound ? "text-warning" : "text-muted"}>
            {state}
          </p>
          {working ? null : !shop.open ? (
            <p className="text-muted">{t("closed")}</p>
          ) : (
            <p className="text-muted">
              {shop.owner_phone_last4
                ? t("ownerPhone", { last4: shop.owner_phone_last4 })
                : t("noOwnerPhone")}
            </p>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          {shop.open && !working && shop.owner_phone_last4 && open !== "connect" ? (
            <button
              type="button"
              className={BUTTON}
              disabled={busy}
              aria-label={`${t("connect")}: ${shop.name}`}
              onClick={() => toggle("connect")}
            >
              {t("connect")}
            </button>
          ) : null}
          {shop.bound && open !== "remove" ? (
            <button
              type="button"
              className={BUTTON}
              disabled={busy}
              aria-label={`${t("remove")}: ${shop.name}`}
              onClick={() => toggle("remove")}
            >
              {t("remove")}
            </button>
          ) : null}
        </div>
      </div>
      {open === "connect" ? (
        <form
          className="max-w-md space-y-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (phone.replace(/\D/g, "").length < 11) setError(t("errors.phone"));
            else void send(phone.trim());
          }}
        >
          <label className="block space-y-1">
            <span className="text-muted">{t("phone")}</span>
            <input
              className="min-h-11 w-full rounded-md border border-border bg-surface px-3 text-text"
              inputMode="tel"
              autoComplete="off"
              maxLength={20}
              value={phone}
              placeholder={t("phonePlaceholder")}
              onChange={(event) => setPhone(event.target.value)}
            />
          </label>
          <p className="text-xs text-muted">{t("phoneHint")}</p>
          <div className="flex flex-wrap gap-2">
            <button type="submit" className={adminPrimaryButtonClass} disabled={busy}>
              {busy ? t("saving") : t("save")}
            </button>
            <button type="button" className={BUTTON} disabled={busy} onClick={() => toggle(null)}>
              {t("cancel")}
            </button>
          </div>
        </form>
      ) : null}
      {open === "remove" ? (
        <div className="space-y-2">
          <p>{t("removeAsk")}</p>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              className="inline-flex min-h-11 items-center rounded-md border border-danger px-3 text-sm font-medium text-danger disabled:opacity-60"
              disabled={busy}
              onClick={() => void send(null)}
            >
              {busy ? t("saving") : t("removeYes")}
            </button>
            <button type="button" className={BUTTON} disabled={busy} onClick={() => toggle(null)}>
              {t("keep")}
            </button>
          </div>
        </div>
      ) : null}
      {error ? (
        <p className="text-danger" role="alert">
          {error}
        </p>
      ) : null}
    </li>
  );
}
