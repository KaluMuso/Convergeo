"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";

import { contactsApi, type Contact } from "../../../../../lib/social/contacts-api";

import { peopleLinkActionClass } from "./people-ui-classes";

type ContactsListProps = { locale: string };

type LoadState = "loading" | "ready" | "error";

export function ContactsList({ locale }: ContactsListProps) {
  const t = useTranslations("social.contacts");
  const [items, setItems] = useState<Contact[]>([]);
  const [loadState, setLoadState] = useState<LoadState>("loading");

  useEffect(() => {
    void contactsApi
      .listContacts()
      .then((data) => {
        setItems(data.items);
        setLoadState("ready");
      })
      .catch(() => setLoadState("error"));
  }, []);

  if (loadState === "loading") {
    return (
      <p className="text-sm text-text-3" aria-live="polite" data-testid="contacts-loading">
        {t("loading")}
      </p>
    );
  }

  if (loadState === "error") {
    return (
      <p className="text-sm text-danger" role="alert" data-testid="contacts-error">
        {t("error")}
      </p>
    );
  }

  if (!items.length) {
    return (
      <p className="text-sm text-text-3" data-testid="contacts-empty">
        {t("empty")}
      </p>
    );
  }

  return (
    <ul
      className="min-w-0 divide-y divide-border overflow-x-hidden rounded border border-border"
      data-testid="contacts-list"
    >
      {items.map((c) => (
        <li key={c.user_id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
          <div className="min-w-0">
            <p className="font-medium text-display-ink break-words">
              {c.display_name ?? c.handle ?? c.user_id}
            </p>
            {c.handle ? <p className="text-sm text-muted">@{c.handle}</p> : null}
          </div>
          <div className="flex w-full flex-wrap gap-2 sm:w-auto sm:justify-end">
            {c.thread_id ? (
              <Link
                href={`/${locale}/account/people/chats/${c.thread_id}`}
                className={peopleLinkActionClass}
              >
                {t("message")}
              </Link>
            ) : null}
            <Link href={`/${locale}/checkout?gift=1`} className={peopleLinkActionClass}>
              {t("gift")}
            </Link>
          </div>
        </li>
      ))}
    </ul>
  );
}
