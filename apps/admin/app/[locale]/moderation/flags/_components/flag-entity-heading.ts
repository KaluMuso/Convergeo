import type { EntityType } from "./api";

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function looksLikeUuid(value: string): boolean {
  return UUID_RE.test(value.trim());
}

/** What staff should read in the queue — never a bare id. */
export function flagEntityHeading(
  entityLabel: string | null | undefined,
  entityId: string,
  entityType: EntityType,
  t: (key: string) => string,
): string {
  const trimmed = entityLabel?.trim();
  if (trimmed && !looksLikeUuid(trimmed)) {
    return trimmed;
  }
  if (entityType === "review") {
    return t("unknownReview");
  }
  if (entityType === "listing") {
    return t("unknownListing");
  }
  if (entityType === "prohibited") {
    return t("unknownProhibited");
  }
  return t("unknownReport");
}
