import { LinkButton } from "@vergeo/ui/src/link-button";
import Link from "next/link";

export type BrowseEmptyActionLabels = {
  browseCategories: string;
  askVergeo: string;
  becomeVendor: string;
};

/**
 * Shared next-step row for sparse-catalog empty states (home, PLP, search, directory).
 */
export function BrowseEmptyActions({
  locale,
  labels,
}: {
  locale: string;
  labels: BrowseEmptyActionLabels;
}) {
  return (
    <div className="mt-1 flex w-full max-w-md flex-wrap justify-center gap-2">
      <LinkButton href={`/${locale}/categories`} variant="secondary" LinkComponent={Link}>
        {labels.browseCategories}
      </LinkButton>
      <LinkButton href={`/${locale}/ask`} variant="secondary" LinkComponent={Link}>
        {labels.askVergeo}
      </LinkButton>
      <LinkButton href={`/${locale}/sell`} variant="primary" LinkComponent={Link}>
        {labels.becomeVendor}
      </LinkButton>
    </div>
  );
}
