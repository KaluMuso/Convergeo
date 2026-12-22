import { Skeleton } from "@vergeo/ui/src/skeleton";

import { MARKETING_MAIN_SHELL_CLASS } from "../../../../lib/marketing-main-shell";

export default function AboutLoading() {
  return (
    <main
      id="marketing-main"
      data-testid="about-loading"
      className={`${MARKETING_MAIN_SHELL_CLASS} max-w-2xl lg:py-8`}
      aria-busy="true"
      aria-hidden="true"
    >
      <div className="space-y-6">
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
