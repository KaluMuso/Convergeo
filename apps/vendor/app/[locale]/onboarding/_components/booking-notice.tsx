import { useTranslations } from "next-intl";

import { useVendorNavCapabilities } from "../../_components/vendor-nav-capabilities-context";

export function BookingNotice({ archetype }: { archetype: string | null }) {
  if (archetype === "service_professional") return <Availability feature="services" />;
  if (archetype === "event_organiser") return <Availability feature="events" />;
  return null;
}

function Availability({ feature }: { feature: "services" | "events" }) {
  const capabilities = useVendorNavCapabilities();
  const t = useTranslations("vendor");
  return capabilities[feature] ? null : (
    <p className="rounded bg-primary/10 p-3 text-sm">{t("onboarding.bookingsClosed")}</p>
  );
}
