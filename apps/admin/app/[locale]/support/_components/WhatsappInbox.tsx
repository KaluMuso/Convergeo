"use client";

import { EmptyState } from "@vergeo/ui/src/empty-state";
import { Skeleton } from "@vergeo/ui/src/skeleton";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { supportApi } from "./api";

type Conversation = {
  peer_phone: string;
  masked_phone: string | null;
  last_message_at: string | null;
  last_preview: string;
  unread_count: number;
};

type WaMessage = {
  id: string;
  direction: string;
  body_text: string;
  created_at: string;
};

export function WhatsappInbox() {
  const t = useTranslations("admin.support.whatsapp");
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [selectedPeer, setSelectedPeer] = useState<string | null>(null);
  const [messages, setMessages] = useState<WaMessage[]>([]);
  const [reply, setReply] = useState("");
  const [loadingList, setLoadingList] = useState(true);
  const [loadingThread, setLoadingThread] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [replyError, setReplyError] = useState<string | null>(null);

  const loadConversations = useCallback(async () => {
    setLoadingList(true);
    setError(null);
    try {
      const data = await supportApi.request<Conversation[]>(
        "/admin/support/whatsapp/conversations",
      );
      setConversations(data);
    } catch {
      setError(t("errors.loadFailed"));
      setConversations([]);
    } finally {
      setLoadingList(false);
    }
  }, [t]);

  const loadThread = useCallback(
    async (peer: string) => {
      setLoadingThread(true);
      setReplyError(null);
      try {
        const data = await supportApi.request<WaMessage[]>(
          `/admin/support/whatsapp/messages?peer=${encodeURIComponent(peer)}`,
        );
        setMessages(data);
        await supportApi.request("/admin/support/whatsapp/read", {
          method: "POST",
          body: JSON.stringify({ peer_phone: peer }),
        });
        void loadConversations();
      } catch {
        setMessages([]);
      } finally {
        setLoadingThread(false);
      }
    },
    [loadConversations],
  );

  useEffect(() => {
    void loadConversations();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- mount refresh only
  }, []);

  useEffect(() => {
    if (selectedPeer) {
      void loadThread(selectedPeer);
    }
  }, [selectedPeer, loadThread]);

  const sendReply = async () => {
    if (!selectedPeer || !reply.trim()) return;
    setSending(true);
    setReplyError(null);
    try {
      const messageId = crypto.randomUUID();
      await supportApi.request("/admin/support/whatsapp/reply", {
        method: "POST",
        body: JSON.stringify({
          message_id: messageId,
          peer_phone: selectedPeer,
          body: reply.trim(),
        }),
      });
      setReply("");
      await loadThread(selectedPeer);
    } catch (err: unknown) {
      const code =
        err && typeof err === "object" && "code" in err
          ? String((err as { code?: string }).code)
          : "";
      if (code === "whatsapp_session_closed") {
        setReplyError(t("errors.windowClosed"));
      } else {
        setReplyError(t("reply.failure"));
      }
    } finally {
      setSending(false);
    }
  };

  const selected = conversations.find((c) => c.peer_phone === selectedPeer);

  return (
    <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
      <section className="space-y-3 rounded-lg border border-border p-3" aria-label={t("title")}>
        {loadingList ? (
          <div data-testid="wa-inbox-loading" aria-busy>
            <Skeleton height="3rem" />
            <Skeleton height="3rem" />
            <Skeleton height="3rem" />
          </div>
        ) : null}
        {error ? <p className="text-sm text-danger">{error}</p> : null}
        {!loadingList && conversations.length === 0 ? (
          <EmptyState
            title={t("empty.title")}
            body={t("empty.body")}
            data-testid="wa-inbox-empty"
          />
        ) : null}
        <ul className="space-y-2">
          {conversations.map((conv) => (
            <li key={conv.peer_phone}>
              <button
                type="button"
                className={`flex min-h-11 w-full flex-col items-start rounded-md border px-3 py-2 text-left text-sm ${
                  selectedPeer === conv.peer_phone
                    ? "border-primary bg-primary-tint"
                    : "border-border"
                }`}
                onClick={() => setSelectedPeer(conv.peer_phone)}
              >
                <span className="font-medium">{conv.masked_phone ?? conv.peer_phone}</span>
                <span className="line-clamp-1 text-muted">{conv.last_preview}</span>
                {conv.unread_count > 0 ? (
                  <span className="text-xs text-primary">
                    {t("unread", { count: conv.unread_count })}
                  </span>
                ) : null}
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section className="space-y-3 rounded-lg border border-border p-3">
        {!selectedPeer ? (
          <p className="text-sm text-muted">{t("selectConversation")}</p>
        ) : (
          <>
            <p className="text-sm font-medium">{selected?.masked_phone ?? selectedPeer}</p>
            <div
              className="max-h-80 space-y-2 overflow-y-auto rounded-md border border-border bg-surface p-3"
              data-testid="wa-thread"
            >
              {loadingThread ? <Skeleton height="2rem" /> : null}
              {messages.map((msg) => (
                <div
                  key={msg.id}
                  className={`text-sm ${
                    msg.direction === "outbound" ? "text-right text-primary" : "text-left text-text"
                  }`}
                >
                  <p className="whitespace-pre-wrap break-words">{msg.body_text}</p>
                </div>
              ))}
            </div>
            <label className="block space-y-1 text-sm">
              <span className="text-muted">{t("reply.label")}</span>
              <textarea
                className="min-h-24 w-full rounded-md border border-border px-3 py-2"
                value={reply}
                onChange={(e) => setReply(e.target.value)}
                placeholder={t("reply.placeholder")}
              />
            </label>
            {replyError ? <p className="text-sm text-danger">{replyError}</p> : null}
            <button
              type="button"
              className="inline-flex min-h-11 items-center justify-center rounded-md bg-primary px-4 text-sm font-medium text-[var(--primary-btn-fg)]"
              disabled={sending || !reply.trim()}
              onClick={() => void sendReply()}
            >
              {sending ? t("reply.submitting") : t("reply.submit")}
            </button>
          </>
        )}
      </section>
    </div>
  );
}
