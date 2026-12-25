"use client";

import { useTranslations } from "next-intl";

import { useAdminPermissions } from "../../../lib/roles-api";
import { AdminHubCard } from "../_components/admin-hub-card";
import { EmptyBlock, LoadingBlock } from "../_components/StateBlocks";

type Destination = { key: string; href: string; title: string; body: string };

export function ModerationDestinations({ destinations }: { destinations: readonly Destination[] }) {
  const t = useTranslations("admin.hubs.moderation");
  const grants = useAdminPermissions();

  if (grants === null) {
    return <LoadingBlock label={t("loading")} rows={2} />;
  }

  const canModerate = grants.unrestricted || grants.permissions.includes("products.manage");
  const visible = destinations.filter(
    (item) => canModerate && (item.key !== "flags" || grants.unrestricted),
  );

  if (!canModerate) {
    return (
      <EmptyBlock
        title={t("emptyPermissionTitle")}
        body={t("emptyPermissionBody")}
        illustration="no-results"
      />
    );
  }

  return (
    <ul
      className="grid list-none gap-3 p-0 sm:grid-cols-2"
      data-testid="moderation-destinations"
      aria-label={t("title")}
    >
      {visible.map((item) => (
        <li key={item.key}>
          <AdminHubCard
            href={item.href}
            title={item.title}
            body={item.body}
            hue={item.key === "flags" ? "red" : "orange"}
          />
        </li>
      ))}
    </ul>
  );
}
