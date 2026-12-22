import { Skeleton } from "@vergeo/ui/src/skeleton";

export default function NotificationsLoading() {
  return (
    <div
      data-testid="notifications-loading"
      className="mt-6 flex w-full flex-col gap-4"
      aria-busy="true"
      aria-hidden="true"
    >
      <div className="space-y-3">
        <Skeleton shape="block" className="h-8 w-48" />
        <Skeleton shape="block" className="h-4 w-full max-w-md" />
        <Skeleton shape="block" className="h-11 w-full" />
        {Array.from({ length: 3 }, (_, index) => (
          <Skeleton key={index} shape="block" className="h-16 w-full rounded-lg" />
        ))}
      </div>
    </div>
  );
}
