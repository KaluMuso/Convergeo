import { Skeleton } from "@vergeo/ui/src/skeleton";
import { getTranslations } from "next-intl/server";

export async function CalendarLoadingShell({ testId }: { testId: string }) {
  const t = await getTranslations("marketing.calendar");
  return (
    <div
      className="motion-fade mx-auto w-full max-w-6xl overflow-x-hidden px-4 py-6"
      role="status"
      aria-live="polite"
      data-testid={testId}
    >
      <span className="sr-only">{t("loading")}</span>
      <div aria-hidden="true" className="flex flex-col gap-4">
        <Skeleton shape="line" width="55%" height="1.6rem" />
        <div className="flex gap-2 overflow-hidden">
          {Array.from({ length: 4 }, (_, i) => (
            <Skeleton
              key={i}
              shape="block"
              width="5.5rem"
              height="2.25rem"
              className="shrink-0 rounded-full"
            />
          ))}
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 6 }, (_, i) => (
            <Skeleton key={i} shape="block" height="8rem" className="w-full rounded-lg" />
          ))}
        </div>
      </div>
    </div>
  );
}
