"use client";

import { useSession } from "@vergeo/auth/use-session";
import { useFormatter, useTranslations } from "next-intl";
import { useEffect, useState } from "react";

import { loadLicences } from "../../_lib/home-work";

export default function LicencesPage() {
  const t = useTranslations("vendor.onboarding.licences");
  const format = useFormatter();
  const { session } = useSession();
  const token = session?.access_token;
  const [items, setItems] = useState<Awaited<ReturnType<typeof loadLicences>> | null>();
  useEffect(() => {
    let cancelled = false;
    setItems(undefined);
    if (token) {
      void loadLicences(() => token)
        .catch(() => null)
        .then((rows) => {
          if (!cancelled) setItems(rows);
        });
    }
    return () => {
      cancelled = true;
    };
  }, [token]);
  return (
    <section className="space-y-3 rounded-xl border border-border bg-surface p-4">
      <h1 className="font-display text-h2">{t("heading")}</h1>
      <p>
        {t(
          items === undefined
            ? "loading"
            : items === null
              ? "error"
              : items.length
                ? "hint"
                : "empty",
        )}
      </p>
      <ul>
        {items?.map((item) => (
          <li className="break-words py-2" key={item.id}>
            {t("expires", {
              regulator: item.regulator,
              date: format.dateTime(new Date(item.expires_on), {
                dateStyle: "long",
                timeZone: "Africa/Lusaka",
              }),
            })}
          </li>
        ))}
      </ul>
    </section>
  );
}
