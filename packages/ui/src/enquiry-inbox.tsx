"use client";

import { useCallback, useEffect, useState } from "react";

import { Button } from "./button";
import { Textarea } from "./textarea";

export type EnquiryThread = {
  id: string;
  status: string;
  subject_title?: string | null;
  last_message_at: string | null;
};

export type EnquiryMessage = {
  id: string;
  sender_role: string;
  body: string;
  created_at: string;
};

export type EnquiryInboxApi = {
  /** Newest first; a short page means there are no older ones. */
  listThreads: (offset: number) => Promise<EnquiryThread[]>;
  /** One page, oldest first; a short page means there is no more. */
  listMessages: (threadId: string, offset: number) => Promise<EnquiryMessage[]>;
  reply: (threadId: string, body: string) => Promise<void>;
  close: (threadId: string) => Promise<void>;
};

export type EnquiryInboxLabels = {
  loading: string;
  loadFailed: string;
  retry: string;
  empty: string;
  unknownSubject: string;
  you: string;
  them: string;
  statusOpen: string;
  statusAnswered: string;
  statusClosed: string;
  replyLabel: string;
  send: string;
  sending: string;
  sendFailed: string;
  close: string;
  closeConfirm: string;
  closeCancel: string;
  closing: string;
  closeFailed: string;
  closedNote: string;
  sent: string;
  sendRejected: string;
  tooFast: string;
  older: string;
};

export type EnquiryInboxProps = {
  api: EnquiryInboxApi;
  viewer: "customer" | "vendor";
  labels: EnquiryInboxLabels;
  formatDate: (iso: string) => string;
};

export const ENQUIRY_MESSAGE_PAGE = 50;
export const ENQUIRY_THREAD_PAGE = 50;
const BODY_MAX = 2000;

async function allMessages(api: EnquiryInboxApi, threadId: string): Promise<EnquiryMessage[]> {
  const messages: EnquiryMessage[] = [];
  for (;;) {
    const page = await api.listMessages(threadId, messages.length);
    messages.push(...page);
    if (page.length < ENQUIRY_MESSAGE_PAGE) return messages;
  }
}

/** The sentence for a failed send, from the API's error code when there is one. */
function sendFailure(error: unknown, labels: EnquiryInboxLabels): string {
  const code = (error as { code?: unknown } | null)?.code;
  if (code === "enquiry.prohibited_content") return labels.sendRejected;
  if (code === "rate_limited" || code === "enquiries.errors.rateLimited") return labels.tooFast;
  if (code === "enquiry.closed") return labels.closedNote;
  return labels.sendFailed;
}

function statusLabel(status: string, labels: EnquiryInboxLabels): string {
  if (status === "closed") return labels.statusClosed;
  return status === "answered" ? labels.statusAnswered : labels.statusOpen;
}

function Conversation({
  api,
  thread,
  viewer,
  labels,
  formatDate,
  onChanged,
  active,
}: EnquiryInboxProps & {
  thread: EnquiryThread;
  onChanged: () => Promise<void>;
  /** False while collapsed: the draft is kept, and messages reload on reopening. */
  active: boolean;
}) {
  const [sent, setSent] = useState(false);
  const [messages, setMessages] = useState<EnquiryMessage[] | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState<"send" | "close" | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoadError(false);
    try {
      setMessages(await allMessages(api, thread.id));
    } catch {
      setLoadError(true);
    }
  }, [api, thread.id]);

  useEffect(() => {
    if (active) void load();
  }, [active, load]);

  const act = async (kind: "send" | "close") => {
    const body = draft.trim();
    if (busy || (kind === "send" && !body)) return;
    setBusy(kind);
    setActionError(null);
    setSent(false);
    try {
      if (kind === "send") {
        await api.reply(thread.id, body);
        setDraft("");
        setSent(true);
        await load();
      } else {
        await api.close(thread.id);
        setConfirming(false);
      }
      await onChanged();
    } catch (error) {
      setActionError(kind === "send" ? sendFailure(error, labels) : labels.closeFailed);
      // The other side may have closed it meanwhile.
      await onChanged();
    } finally {
      setBusy(null);
    }
  };

  if (loadError) {
    return (
      <div className="space-y-2">
        <p role="alert" className="text-sm text-danger">
          {labels.loadFailed}
        </p>
        <Button variant="secondary" loadingLabel={labels.loading} onClick={() => void load()}>
          {labels.retry}
        </Button>
      </div>
    );
  }
  if (!messages) {
    return (
      <p role="status" className="text-sm text-text-2">
        {labels.loading}
      </p>
    );
  }

  return (
    <div className="space-y-3">
      <ul className="space-y-2">
        {messages.map((message) => (
          <li
            key={message.id}
            className={
              message.sender_role === viewer
                ? "ml-6 rounded-card bg-primary/5 px-3 py-2"
                : "mr-6 rounded-card bg-bg-2 px-3 py-2"
            }
          >
            <p className="text-xs text-text-3">
              {message.sender_role === viewer ? labels.you : labels.them}
              {" · "}
              {formatDate(message.created_at)}
            </p>
            <p className="whitespace-pre-wrap break-words text-sm text-text">{message.body}</p>
          </li>
        ))}
      </ul>

      {actionError ? (
        <p role="alert" className="text-sm text-danger">
          {actionError}
        </p>
      ) : null}

      <p role="status" className="sr-only">
        {sent ? labels.sent : ""}
      </p>

      {thread.status === "closed" ? (
        <p className="text-sm text-text-2">{labels.closedNote}</p>
      ) : (
        <>
          <label className="flex flex-col gap-1 text-sm text-text">
            {labels.replyLabel}
            <Textarea
              value={draft}
              readOnly={busy === "send"}
              maxLength={BODY_MAX}
              onChange={(event) => setDraft(event.target.value)}
            />
          </label>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Button
              loading={busy === "send"}
              loadingLabel={labels.sending}
              disabled={busy === "close" || (busy === null && draft.trim() === "")}
              onClick={() => void act("send")}
            >
              {labels.send}
            </Button>
            {confirming ? (
              <span className="flex flex-wrap gap-2">
                <Button
                  variant="destructive"
                  loading={busy === "close"}
                  loadingLabel={labels.closing}
                  autoFocus
                  disabled={busy === "send"}
                  onClick={() => void act("close")}
                >
                  {labels.closeConfirm}
                </Button>
                <Button
                  variant="secondary"
                  loadingLabel={labels.closing}
                  disabled={busy !== null}
                  onClick={() => setConfirming(false)}
                >
                  {labels.closeCancel}
                </Button>
              </span>
            ) : (
              <Button
                variant="ghost"
                loadingLabel={labels.closing}
                disabled={busy !== null}
                onClick={() => setConfirming(true)}
              >
                {labels.close}
              </Button>
            )}
          </div>
        </>
      )}
    </div>
  );
}

/** Buyer↔shop enquiry threads, for either side. Data access is the caller's. */
export function EnquiryInbox({ api, viewer, labels, formatDate }: EnquiryInboxProps) {
  const [threads, setThreads] = useState<EnquiryThread[] | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);
  const [opened, setOpened] = useState<ReadonlySet<string>>(new Set());
  const [pages, setPages] = useState(1);
  const [hasOlder, setHasOlder] = useState(false);

  const load = useCallback(async () => {
    try {
      const all: EnquiryThread[] = [];
      let more = true;
      for (let page = 0; page < pages && more; page += 1) {
        const rows = await api.listThreads(all.length);
        all.push(...rows);
        more = rows.length === ENQUIRY_THREAD_PAGE;
      }
      setThreads(all);
      setHasOlder(more);
      setLoadError(false);
    } catch {
      setLoadError(true);
    }
  }, [api, pages]);

  useEffect(() => {
    void load();
  }, [load]);

  if (!threads) {
    return loadError ? (
      <div className="space-y-2">
        <p role="alert" className="text-sm text-danger">
          {labels.loadFailed}
        </p>
        <Button variant="secondary" loadingLabel={labels.loading} onClick={() => void load()}>
          {labels.retry}
        </Button>
      </div>
    ) : (
      <p role="status" className="text-sm text-text-2">
        {labels.loading}
      </p>
    );
  }

  if (threads.length === 0) {
    return <p className="text-sm text-text-2">{labels.empty}</p>;
  }

  return (
    <div className="space-y-3">
      {loadError ? (
        <p role="alert" className="text-sm text-danger">
          {labels.loadFailed}
        </p>
      ) : null}
      <ul className="space-y-3">
        {threads.map((thread) => (
          <li key={thread.id} className="rounded-card border border-border bg-surface">
            <button
              type="button"
              aria-expanded={openId === thread.id}
              onClick={() => {
                setOpenId(openId === thread.id ? null : thread.id);
                setOpened((current) => new Set(current).add(thread.id));
              }}
              className="flex min-h-11 w-full items-start justify-between gap-3 px-4 py-3 text-left focus-visible:outline-none focus-visible:shadow-focusRing"
            >
              <span className="min-w-0 break-words font-medium text-text">
                {thread.subject_title ?? labels.unknownSubject}
                {thread.last_message_at ? (
                  <span className="block text-xs font-normal text-text-3">
                    {formatDate(thread.last_message_at)}
                  </span>
                ) : null}
              </span>
              <span className="shrink-0 rounded-pill bg-bg-2 px-2 py-0.5 text-xs text-text-2">
                {statusLabel(thread.status, labels)}
              </span>
            </button>
            {opened.has(thread.id) ? (
              <div hidden={openId !== thread.id} className="border-t border-border px-4 py-3">
                <Conversation
                  api={api}
                  thread={thread}
                  viewer={viewer}
                  labels={labels}
                  formatDate={formatDate}
                  onChanged={load}
                  active={openId === thread.id}
                />
              </div>
            ) : null}
          </li>
        ))}
      </ul>
      {hasOlder ? (
        <Button
          variant="secondary"
          loadingLabel={labels.loading}
          onClick={() => setPages((count) => count + 1)}
        >
          {labels.older}
        </Button>
      ) : null}
    </div>
  );
}
