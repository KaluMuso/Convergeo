"use client";

import { useSession } from "@vergeo/auth/use-session";
import { useLocale, useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { Button, Input } from "../../listings/new/_lib/ui";
import { validateKycImageFile } from "../../onboarding/_lib/kyc-image";
import {
  createSupplierInvoiceClient,
  type SupplierInvoiceClient,
  type SupplierInvoiceReceipt,
} from "../_lib/supplier-invoice-client";

type Props = { client?: SupplierInvoiceClient };

/**
 * Private supplier photo. The shop sees only that it was received; nobody but a
 * full admin can open the picture, so there is no preview and no link here.
 */
export function SupplierInvoiceCard({ client: injected }: Props) {
  const t = useTranslations("vendor.settings.supplierInvoice");
  const locale = useLocale();
  const { session } = useSession();
  const token = session?.access_token ?? null;
  const getToken = useCallback(() => token, [token]);
  const client = useMemo(
    () => injected ?? createSupplierInvoiceClient(getToken),
    [injected, getToken],
  );

  const [items, setItems] = useState<SupplierInvoiceReceipt[] | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [note, setNote] = useState("");
  const [sending, setSending] = useState(false);
  const [message, setMessage] = useState<{ tone: "ok" | "error"; key: string } | null>(null);

  const hasToken = token !== null;
  useEffect(() => {
    if (!hasToken) return;
    let cancelled = false;
    client
      .list()
      .then((response) => {
        if (!cancelled) setItems(response.items);
      })
      .catch(() => {
        if (!cancelled) setLoadFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, [client, hasToken]);

  const onChoose = (chosen: File | null) => {
    setMessage(null);
    if (chosen === null) {
      setFile(null);
      return;
    }
    const problem = validateKycImageFile(chosen);
    if (problem) {
      setFile(null);
      setMessage({ tone: "error", key: problem === "too_large" ? "tooLarge" : "invalidType" });
      return;
    }
    setFile(chosen);
  };

  const send = async () => {
    if (!file) return;
    setSending(true);
    setMessage(null);
    try {
      const receipt = await client.send(file, note);
      setItems((current) => [receipt, ...(current ?? [])]);
      setFile(null);
      setNote("");
      setMessage({ tone: "ok", key: "sent" });
    } catch {
      setMessage({ tone: "error", key: "failed" });
    } finally {
      setSending(false);
    }
  };

  const dateLabel = (iso: string) => {
    const date = new Date(iso);
    return Number.isNaN(date.getTime()) ? "" : date.toLocaleDateString(locale);
  };

  return (
    <div className="flex flex-col gap-3" data-testid="supplier-invoice-card">
      <p className="text-sm text-text-2">{t("body")}</p>

      <label className="flex flex-col gap-1 text-sm">
        <span>{t("chooseFile")}</span>
        <input
          type="file"
          accept="image/jpeg,image/png,image/webp"
          data-testid="supplier-invoice-file"
          onChange={(event) => onChoose(event.target.files?.[0] ?? null)}
        />
      </label>
      <div className="flex flex-col gap-1">
        <label htmlFor="supplier-invoice-note" className="text-sm font-medium text-text">
          {t("noteLabel")}
        </label>
        <Input
          id="supplier-invoice-note"
          value={note}
          maxLength={200}
          disabled={sending}
          onChange={(event) => setNote(event.target.value)}
        />
      </div>
      <Button
        type="button"
        disabled={!file || sending}
        loading={sending}
        loadingLabel={t("uploading")}
        data-testid="supplier-invoice-send"
        onClick={() => void send()}
      >
        {t("upload")}
      </Button>

      {message ? (
        <p
          role={message.tone === "error" ? "alert" : "status"}
          className={message.tone === "error" ? "text-sm text-danger" : "text-sm text-text-2"}
          data-testid="supplier-invoice-message"
        >
          {t(message.key)}
        </p>
      ) : null}

      {loadFailed ? <p className="text-sm text-danger">{t("loadFailed")}</p> : null}
      {items && items.length === 0 ? <p className="text-sm text-text-2">{t("none")}</p> : null}
      {items && items.length > 0 ? (
        <ul className="flex flex-col gap-1 text-sm" data-testid="supplier-invoice-list">
          {items.map((item) => (
            <li key={item.id}>{t("receivedOn", { date: dateLabel(item.received_at) })}</li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
