"use client";

import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";

import { useAdminPermissions } from "../../../../lib/roles-api";

import { SupportInbox } from "./SupportInbox";
import { WhatsAppInboundInbox } from "./WhatsAppInboundInbox";

type Panel = "lookup" | "whatsapp";

const FOCUS_RING = "focus-visible:outline-none focus-visible:shadow-focusRing";

function readPanel(search: string): Panel | null {
  const value = new URLSearchParams(search).get("panel");
  return value === "whatsapp" ? "whatsapp" : null;
}

export function SupportWorkspace({ locale }: { locale: string }) {
  const t = useTranslations("admin.support");
  const grants = useAdminPermissions();
  const canSeeWhatsapp = grants?.unrestricted === true;
  const [panel, setPanel] = useState<Panel>("lookup");

  useEffect(() => {
    const fromUrl = readPanel(window.location.search);
    if (fromUrl === "whatsapp" && canSeeWhatsapp) {
      setPanel("whatsapp");
    }
  }, [canSeeWhatsapp]);

  const selectPanel = (next: Panel) => {
    setPanel(next);
    const params = new URLSearchParams(window.location.search);
    if (next === "whatsapp") params.set("panel", "whatsapp");
    else params.delete("panel");
    const query = params.toString();
    const path = `${window.location.pathname}${query ? `?${query}` : ""}`;
    window.history.replaceState(null, "", path);
  };

  return (
    <div className="min-w-0 max-w-full space-y-6 overflow-x-clip" data-testid="support-workspace">
      <div
        role="tablist"
        aria-label={t("workspaceTabsLabel")}
        className="admin-segmented max-w-full"
      >
        <button
          type="button"
          role="tab"
          aria-selected={panel === "lookup"}
          data-testid="support-tab-lookup"
          className={`${panel === "lookup" ? "is-active" : "border border-transparent text-text"} ${FOCUS_RING}`}
          onClick={() => selectPanel("lookup")}
        >
          {t("workspaceTabLookup")}
        </button>
        {canSeeWhatsapp ? (
          <button
            type="button"
            role="tab"
            aria-selected={panel === "whatsapp"}
            data-testid="support-tab-whatsapp"
            className={`${panel === "whatsapp" ? "is-active" : "border border-transparent text-text"} ${FOCUS_RING}`}
            onClick={() => selectPanel("whatsapp")}
          >
            {t("workspaceTabWhatsapp")}
          </button>
        ) : null}
      </div>

      {panel === "whatsapp" && canSeeWhatsapp ? (
        <WhatsAppInboundInbox locale={locale} />
      ) : (
        <SupportInbox locale={locale} />
      )}
    </div>
  );
}
