import type { BusinessArchetype } from "../onboarding/_lib/types";

const archetypes = {
  shop: "registered_retailer",
  services: "service_professional",
  events: "event_organiser",
  wholesale: "importer_wholesaler",
  delivery: "transporter",
} satisfies Record<string, BusinessArchetype>;

export function joinArchetype(type: unknown) {
  return typeof type === "string" && Object.hasOwn(archetypes, type)
    ? archetypes[type as keyof typeof archetypes]
    : "";
}

export function joinPath(locale: string, type: unknown, src: unknown) {
  const query = new URLSearchParams();
  if (typeof type === "string" && joinArchetype(type)) query.set("type", type);
  if (typeof src === "string" && /^[a-zA-Z0-9_-]{1,64}$/.test(src)) query.set("src", src);
  return `/${locale}/onboarding${query.size ? "?" + query : ""}`;
}
