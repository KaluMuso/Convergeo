import type { ServiceVertical } from "./services-client";

/** Mirrors API `derive_archetype` / `VERTICAL_ARCHETYPE` (appointment = beauty, tailoring, auto). */
const VERTICAL_ARCHETYPE: Record<ServiceVertical, string> = {
  beauty: "appointment",
  tailoring: "appointment",
  auto: "appointment",
  "food-catering": "professional",
  "printing-creative": "professional",
  "home-services": "on_site",
  "tech-services": "professional",
  cleaning: "on_site",
  logistics: "professional",
  packaging: "professional",
};

export function deriveArchetype(category: ServiceVertical): string {
  return VERTICAL_ARCHETYPE[category] ?? "professional";
}

export function isAppointmentCategory(category: ServiceVertical): boolean {
  return deriveArchetype(category) === "appointment";
}
