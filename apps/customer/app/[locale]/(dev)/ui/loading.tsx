import { Skeleton } from "@vergeo/ui/src/skeleton";

export default function UiPreviewLoading() {
  return (
    <main
      className="motion-fade mx-auto flex max-w-3xl flex-col gap-6 px-4 py-6"
      aria-hidden="true"
      data-testid="ui-preview-loading"
    >
      <Skeleton shape="line" width="30%" height="0.75rem" />
      <Skeleton shape="line" width="70%" height="2rem" />
      <div className="flex flex-wrap gap-2">
        {Array.from({ length: 4 }, (_, i) => (
          <Skeleton key={i} height="2.75rem" width="7rem" className="rounded-pill" />
        ))}
      </div>
      <Skeleton height="10rem" className="rounded-lg" />
    </main>
  );
}
