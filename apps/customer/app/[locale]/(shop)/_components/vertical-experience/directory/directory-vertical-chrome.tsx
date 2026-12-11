import { glassClass } from "@vergeo/ui/src/glass";
import { VerticalChrome } from "@vergeo/ui/src/vertical-chrome";

import type { BrandTheme } from "@vergeo/ui/src/brand-theme";

export type VerticalChromeLabels = {
  back: string;
  trustStrip: string;
  vendorMarkAria: string;
};

type DirectoryVerticalChromeProps = {
  /** Storefront `vertical_shell_v2`. Off renders nothing. */
  enabled: boolean;
  labels: VerticalChromeLabels | null;
  title: string;
  backHref: string;
  vendorName?: string | null;
  brandTheme?: BrandTheme | null;
};

function vendorMarkAria(template: string, vendor: string): string {
  return template.replace("{vendor}", vendor);
}

/**
 * Optional v2 chrome for a shop page. Flag off renders null so the
 * directory layout is unchanged.
 */
export function DirectoryVerticalChrome({
  enabled,
  labels,
  title,
  backHref,
  vendorName,
  brandTheme,
}: DirectoryVerticalChromeProps) {
  if (!enabled || !labels) {
    return null;
  }

  const vendor = vendorName?.trim() || undefined;

  return (
    <div data-testid="directory-vertical-chrome">
      <VerticalChrome
        placement="flow"
        titleAs="p"
        title={title}
        backHref={backHref}
        backLabel={labels.back}
        vendorName={vendor}
        vendorMarkAria={vendor ? vendorMarkAria(labels.vendorMarkAria, vendor) : undefined}
        brandTheme={brandTheme}
      />
      <p
        className={`m-0 px-3 py-2 text-center text-xs text-text ${glassClass("strip")}`}
        data-testid="directory-vertical-trust"
      >
        {labels.trustStrip}
      </p>
    </div>
  );
}
