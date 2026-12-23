"use client";

import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { contactsApi, type ChatMessage } from "../../../../../lib/social/contacts-api";

import { peopleFieldClass, peoplePrimaryBtnClass } from "./people-ui-classes";

type ChatPanelProps = { threadId: string; selfId?: string };

type LoadState = "loading" | "ready" | "error";

export function ChatPanel({ threadId }: ChatPanelProps) {
  const t = useTranslations("social.chat");
  const tErrors = useTranslations("social.errors");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);

  const load = useCallback(() => {
    void contactsApi
      .listMessages(threadId)
      .then((data) => {
        setMessages([...data.items].reverse());
        setLoadState("ready");
      })
      .catch(() => {
        setMessages([]);
        setLoadState("error");
      });
  }, [threadId]);

  useEffect(() => {
    setLoadState("loading");
    load();
    const timer = window.setInterval(load, 15_000);
    return () => window.clearInterval(timer);
  }, [load]);

  const send = async () => {
    if (!draft.trim()) return;
    setSending(true);
    try {
      await contactsApi.sendMessage(threadId, draft.trim());
      setDraft("");
      load();
    } finally {
      setSending(false);
    }
  };

  return (
    <div
      className="mx-auto flex min-w-0 max-w-lg flex-col gap-4 overflow-x-hidden"
      data-testid="people-chat-panel"
    >
      <ul
        className="min-h-[240px] space-y-2 rounded border border-border p-3"
        aria-busy={loadState === "loading"}
        aria-live="polite"
        data-testid="chat-message-list"
      >
        {loadState === "loading" ? <li className="text-sm text-text-3">{t("loading")}</li> : null}
        {loadState === "error" ? (
          <li className="text-sm text-danger">{tErrors("loadFailed")}</li>
        ) : null}
        {loadState === "ready" && messages.length === 0 ? (
          <li className="text-sm text-text-3">{t("empty")}</li>
        ) : null}
        {messages.map((m) => (
          <li key={m.id} className="text-sm">
            <span className="text-muted">{new Date(m.created_at).toLocaleTimeString()}</span>
            <p>{m.body}</p>
          </li>
        ))}
      </ul>
      <div className="flex min-w-0 gap-2">
        <label className="sr-only" htmlFor="people-chat-input">
          {t("messageLabel")}
        </label>
        <input
          id="people-chat-input"
          className={`min-w-0 flex-1 ${peopleFieldClass}`}
          placeholder={t("placeholder")}
          value={draft}
          disabled={loadState === "error"}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              void send();
            }
          }}
        />
        <button
          type="button"
          disabled={sending || loadState === "error" || !draft.trim()}
          className={peoplePrimaryBtnClass}
          onClick={() => void send()}
        >
          {t("send")}
        </button>
      </div>
      <p className="sr-only">{t("polling")}</p>
    </div>
  );
}
