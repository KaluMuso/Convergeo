import notifications from "@vergeo/i18n/messages/en/notifications.json";
import { Skeleton } from "@vergeo/ui/src/skeleton";

export default function NotificationsLoading() {
  const loadingLabel = notifications.center.loading;
  return (
    <div
      data-testid="notifications-loading"
      className="mt-6 flex w-full flex-col gap-4"
      aria-busy="true"
    >
      <span className="sr-only">{loadingLabel}</span>
      <div aria-hidden="true" className="space-y-3">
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
