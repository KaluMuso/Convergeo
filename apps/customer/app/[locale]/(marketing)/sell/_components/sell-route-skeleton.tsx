import { Skeleton } from "@vergeo/ui/src/skeleton";

export function SellRouteSkeleton({ testId }: { testId: string }) {
  return (
    <main
      id="marketing-main"
      className="motion-fade min-w-0 overflow-x-hidden"
      aria-hidden="true"
      data-testid={testId}
    >
      <div className="border-b border-border px-4 py-10 sm:py-14">
        <div className="mx-auto flex w-full max-w-3xl flex-col gap-4">
          <Skeleton shape="line" width="40%" height="0.75rem" />
          <Skeleton shape="line" width="90%" height="2.25rem" />
          <Skeleton shape="line" width="100%" height="1rem" />
          <Skeleton shape="line" width="70%" height="1rem" />
          <div className="flex flex-col gap-3 pt-2 sm:flex-row">
            <Skeleton height="2.75rem" className="w-full sm:max-w-[12rem]" />
            <Skeleton height="2.75rem" className="w-full sm:max-w-[12rem]" />
          </div>
        </div>
      </div>
      <div className="mx-auto max-w-3xl space-y-6 px-4 py-10">
        <Skeleton shape="line" width="50%" height="1.5rem" />
        <Skeleton height="12rem" className="rounded-lg" />
      </div>
    </main>
  );
}
