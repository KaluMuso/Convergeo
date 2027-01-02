import { EmptyState } from "@vergeo/ui/src/empty-state";
import { LinkButton } from "@vergeo/ui/src/link-button";
import Link from "next/link";

export type CategoryCatalogUnavailableLabels = {
  title: string;
  body: string;
  retry: string;
};

type CategoryCatalogUnavailableProps = {
  retryHref: string;
  labels: CategoryCatalogUnavailableLabels;
};

/** Category PLP when the catalogue API could not be reached — same copy as search failure. */
export function CategoryCatalogUnavailable({ retryHref, labels }: CategoryCatalogUnavailableProps) {
  return (
    <EmptyState
      title={labels.title}
      body={labels.body}
      action={
        <LinkButton
          href={retryHref}
          variant="primary"
          className="rounded-lg text-sm"
          LinkComponent={Link}
          data-testid="plp-unavailable-retry"
        >
          {labels.retry}
        </LinkButton>
      }
      data-testid="plp-unavailable"
    />
  );
}
