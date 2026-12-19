import marketing from "@vergeo/i18n/messages/en/marketing.json";
import { Skeleton } from "@vergeo/ui/src/skeleton";

export default function AboutLoading() {
  const loadingLabel = marketing.about.states.loading;
  return (
    <main
      id="marketing-main"
      data-testid="about-loading"
      className="mx-auto w-full max-w-2xl px-4 py-8"
      aria-busy="true"
    >
      <span className="sr-only">{loadingLabel}</span>
      <div aria-hidden="true" className="space-y-6">
        <Skeleton shape="block" className="h-4 w-24" />
        <Skeleton shape="block" className="h-10 w-full max-w-md" />
        <Skeleton shape="block" className="h-4 w-full" />
        <Skeleton shape="block" className="h-4 w-5/6" />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          {Array.from({ length: 4 }, (_, index) => (
            <Skeleton key={index} shape="block" className="h-24 w-full rounded-lg" />
          ))}
        </div>
      </div>
    </main>
  );
}
