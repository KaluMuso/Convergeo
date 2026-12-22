/**
 * Event and service categories stay out of the product search filter while those
 * verticals are off. A product such as light-hardware/plumbing keeps its own root
 * and still shows.
 */
const EVENT_ROOTS = new Set(["event-tickets", "events"]);
const SERVICE_ROOTS = new Set([
  "services",
  "lodging",
  "property",
  "fitness",
  "rentals",
  "family-fun",
  "staffing",
  "plumbing",
]);

export function isPilotSearchCategoryVisible(
  path: string,
  availability: { services: boolean; events: boolean },
): boolean {
  const root = path.replace(/^\/+/, "").split("/").filter(Boolean)[0] ?? "";
  if (!availability.events && EVENT_ROOTS.has(root)) {
    return false;
  }
  if (!availability.services && SERVICE_ROOTS.has(root)) {
    return false;
  }
  return true;
}
