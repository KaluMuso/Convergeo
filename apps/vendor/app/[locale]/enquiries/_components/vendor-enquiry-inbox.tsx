"use client";

import { useSession } from "@vergeo/auth/use-session";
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

import { getApiBaseUrl } from "../../../../lib/api-base-url";
import { ListSkeleton } from "../../_components/vendor-skeletons";

export function VendorEnquiryInbox() {
  const t = useTranslations("vendor.enquiries");
  const locale = useLocale();
  const { session, loading } = useSession();
  const token = session?.access_token;

  const api = useMemo<EnquiryInboxApi>(() => {
    const client = createApiClient({ baseUrl: getApiBaseUrl(), getToken: () => token ?? null });
    return {
      listThreads: async (offset) =>
        (
          await client.request<{ items: EnquiryThread[] }>(
            `/enquiries?role=vendor&limit=50&offset=${offset}`,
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
  }, [token]);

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
        <h1 className="font-display text-h2 text-display-ink">{t("title")}</h1>
        <p className="text-sm text-text-2">{t("intro")}</p>
      </header>
      {loading || !token ? (
        <ListSkeleton label={t("loading")} rows={2} />
      ) : (
        <EnquiryInbox
          api={api}
          viewer="vendor"
          labels={labels}
          formatDate={(iso) => formatLusakaDate(new Date(iso), locale)}
        />
      )}
    </div>
  );
}
