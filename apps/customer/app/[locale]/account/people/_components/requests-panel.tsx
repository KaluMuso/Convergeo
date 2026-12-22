"use client";

import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";

import { contactsApi, type ContactRequest } from "../../../../../lib/social/contacts-api";

import { peoplePrimaryBtnClass, peopleSecondaryBtnClass } from "./people-ui-classes";

type LoadState = "loading" | "ready" | "error";

export function RequestsPanel() {
  const t = useTranslations("social.requests");
  const tErrors = useTranslations("social.errors");
  const [incoming, setIncoming] = useState<ContactRequest[]>([]);
  const [outgoing, setOutgoing] = useState<ContactRequest[]>([]);
  const [loadState, setLoadState] = useState<LoadState>("loading");

  const reload = () => {
    setLoadState("loading");
    Promise.all([contactsApi.listRequests("in"), contactsApi.listRequests("out")])
      .then(([inData, outData]) => {
        setIncoming(inData.items);
        setOutgoing(outData.items);
        setLoadState("ready");
      })
      .catch(() => setLoadState("error"));
  };

  useEffect(() => {
    reload();
  }, []);

  if (loadState === "loading") {
    return (
      <p className="text-sm text-text-3" aria-live="polite" data-testid="requests-loading">
        {t("loading")}
      </p>
    );
  }

  if (loadState === "error") {
    return (
      <p className="text-sm text-danger" role="alert" data-testid="requests-error">
        {tErrors("loadFailed")}
      </p>
    );
  }

  return (
    <div className="min-w-0 space-y-8 overflow-x-hidden" data-testid="requests-panel">
      <section>
        <h3 className="mb-3 font-semibold">{t("incoming")}</h3>
        {incoming.length === 0 ? (
          <p className="text-sm text-muted">{t("empty")}</p>
        ) : (
          <RequestRows items={incoming} onChange={reload} t={t} incoming />
        )}
      </section>
      <section>
        <h3 className="mb-3 font-semibold">{t("outgoing")}</h3>
        {outgoing.length === 0 ? (
          <p className="text-sm text-muted">{t("empty")}</p>
        ) : (
          <RequestRows items={outgoing} onChange={reload} t={t} />
        )}
      </section>
    </div>
  );
}

const REQUEST_STATUS_KEYS = ["pending", "accepted", "ignored", "cancelled"] as const;

type RequestStatusKey = (typeof REQUEST_STATUS_KEYS)[number];

function requestStatusLabel(
  request: ContactRequest,
  t: ReturnType<typeof useTranslations>,
  incoming: boolean,
): string {
  if (request.outgoing && !incoming) {
    return t("pending");
  }
  const status = request.status as RequestStatusKey;
  if (REQUEST_STATUS_KEYS.includes(status)) {
    return t(`status.${status}`);
  }
  return t("pending");
}

function RequestRows({
  items,
  onChange,
  t,
  incoming = false,
}: {
  items: ContactRequest[];
  onChange: () => void;
  t: ReturnType<typeof useTranslations>;
  incoming?: boolean;
}) {
  return (
    <ul className="space-y-3">
      {items.map((r) => (
        <li key={r.id} className="rounded border border-border p-3 text-sm">
          <p className="font-medium break-words">{r.note ?? r.id}</p>
          <p className="text-muted">{requestStatusLabel(r, t, incoming)}</p>
          {incoming ? (
            <div className="mt-2 flex flex-wrap gap-2">
              <button
                type="button"
                className={peoplePrimaryBtnClass}
                onClick={() => void contactsApi.acceptRequest(r.id).then(onChange)}
              >
                {t("accept")}
              </button>
              <button
                type="button"
                className={peopleSecondaryBtnClass}
                onClick={() => void contactsApi.ignoreRequest(r.id).then(onChange)}
              >
                {t("ignore")}
              </button>
              <button
                type="button"
                className={peopleSecondaryBtnClass}
                onClick={() => void contactsApi.blockUser(r.from_user).then(onChange)}
              >
                {t("block")}
              </button>
            </div>
          ) : (
            <p className="mt-1 text-xs text-muted" data-testid="outgoing-status">
              {t("pending")}
            </p>
          )}
        </li>
      ))}
    </ul>
  );
}
