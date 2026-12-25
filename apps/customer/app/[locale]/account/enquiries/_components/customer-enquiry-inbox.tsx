"use client";

import { createApiClient } from "@vergeo/config";
import { formatLusakaDate } from "@vergeo/i18n";
import {
  EnquiryInbox,
  type EnquiryInboxApi,
  type EnquiryInboxLabels,
  type EnquiryMessage,
  type EnquiryThread,
} from "@vergeo/ui/src/enquiry-inbox";
import { useLocale, useTranslations } from "next-intl";
import { useMemo } from "react";

import { getApiBaseUrl } from "../../../../../lib/api-base-url";
import { useSession } from "../../../../../lib/customer-session";

export function CustomerEnquiryInbox() {
  const t = useTranslations("account.enquiries");
  const locale = useLocale();
  // The live session, so a token refresh does not break an open conversation.
  const { session } = useSession();
  const accessToken = session?.access_token;

  const api = useMemo<EnquiryInboxApi>(() => {
    const client = createApiClient({
      baseUrl: getApiBaseUrl(),
      getToken: () => accessToken ?? null,
    });
    return {
      listThreads: async (offset) =>
        (
          await client.request<{ items: EnquiryThread[] }>(
            `/enquiries?role=customer&limit=50&offset=${offset}`,
          )
        ).items,
      listMessages: async (id, offset) =>
        (
          await client.request<{ items: EnquiryMessage[] }>(
            `/enquiries/${id}/messages?limit=50&offset=${offset}`,
          )
        ).items,
      reply: async (id, body) => {
        await client.request(`/enquiries/${id}/messages`, {
          method: "POST",
          body: JSON.stringify({ body }),
        });
      },
      close: async (id) => {
        await client.request(`/enquiries/${id}/close`, { method: "POST" });
      },
    };
  }, [accessToken]);

  const labels: EnquiryInboxLabels = {
    loading: t("loading"),
    loadFailed: t("loadFailed"),
    retry: t("retry"),
    empty: t("empty"),
    unknownSubject: t("unknownSubject"),
    you: t("you"),
    them: t("them"),
    statusOpen: t("statusOpen"),
    statusAnswered: t("statusAnswered"),
    statusClosed: t("statusClosed"),
    replyLabel: t("replyLabel"),
    send: t("send"),
    sending: t("sending"),
    sendFailed: t("sendFailed"),
    close: t("close"),
    closeConfirm: t("closeConfirm"),
    closeCancel: t("closeCancel"),
    closing: t("closing"),
    closeFailed: t("closeFailed"),
    closedNote: t("closedNote"),
    sent: t("sent"),
    sendRejected: t("sendRejected"),
    tooFast: t("tooFast"),
    older: t("older"),
  };

  return (
    <div className="space-y-4">
      <header className="space-y-1">
        <h2 className="font-display text-h2 text-display-ink">{t("title")}</h2>
        <p className="text-sm text-text-2">{t("intro")}</p>
      </header>
      {accessToken ? (
        <EnquiryInbox
          api={api}
          viewer="customer"
          labels={labels}
          formatDate={(iso) => formatLusakaDate(new Date(iso), locale)}
        />
      ) : (
        <p role="status" className="text-sm text-text-2">
          {t("loading")}
        </p>
      )}
    </div>
  );
}
