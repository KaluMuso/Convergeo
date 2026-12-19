import { Skeleton } from "@vergeo/ui/src/skeleton";
import { getTranslations } from "next-intl/server";

export async function BrowseLoadingShell({ testId }: { testId: string }) {
  const t = await getTranslations("marketing.browse");
  return (
    <div
      className="motion-fade mx-auto w-full max-w-6xl overflow-x-hidden px-4 py-6"
      role="status"
      aria-live="polite"
      data-testid={testId}
    >
      <span className="sr-only">{t("loading")}</span>
      <div aria-hidden="true" className="flex flex-col gap-4">
        <Skeleton shape="line" width="50%" height="1.5rem" />
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
          {Array.from({ length: 6 }, (_, i) => (
            <Skeleton key={i} shape="block" className="aspect-[3/4] w-full rounded-lg" />
          ))}
        </div>
      </div>
    </div>
  );
}
