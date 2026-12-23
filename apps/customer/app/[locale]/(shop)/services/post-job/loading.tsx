import { Skeleton } from "@vergeo/ui/src/skeleton";

export default function PostJobLoading() {
  return (
    <div
      className="motion-fade mx-auto flex w-full min-w-0 max-w-[360px] flex-col gap-4 py-6"
      aria-hidden="true"
      data-testid="post-job-loading"
    >
      <Skeleton shape="line" width="75%" height="1.75rem" />
      <Skeleton shape="line" width="100%" height="0.9rem" />
      {Array.from({ length: 5 }, (_, i) => (
        <Skeleton key={i} height="2.75rem" className="rounded-md" />
      ))}
      <Skeleton height="2.75rem" className="rounded-md" />
    </div>
  );
}
