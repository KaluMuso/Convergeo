import type { BadgeVariant } from "@vergeo/ui/src/badge";

export type BookedJobStage = "unpaid" | "to_do" | "to_confirm" | "completed";

export type BookedJob = {
  id: string;
  order_id: string;
  category: string;
  category_label: string;
  service_area: string | null;
  description: string;
  preferred_date: string | null;
  total_ngwee: number;
  stage: BookedJobStage;
  since: string;
};

export const STAGE_BADGE: Record<BookedJobStage, BadgeVariant> = {
  unpaid: "selling_fast",
  to_do: "new",
  to_confirm: "public",
  completed: "free",
};

type CategoryTranslator = { (key: never): string; has: (key: never) => boolean };

/** Translated name where we have one; otherwise the name set in the category admin. */
export function jobCategoryLabel(
  job: { category: string; category_label: string },
  t: CategoryTranslator,
): string {
  const key = `categories.${job.category.replaceAll("-", "_")}` as never;
  return t.has(key) ? t(key) : job.category_label;
}
