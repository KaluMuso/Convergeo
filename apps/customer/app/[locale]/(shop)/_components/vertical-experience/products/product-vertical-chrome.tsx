import { glassClass } from "@vergeo/ui/src/glass";
import { VerticalChrome } from "@vergeo/ui/src/vertical-chrome";

export type VerticalChromeLabels = {
  back: string;
  trustStrip: string;
  vendorMarkAria: string;
};

type ProductVerticalChromeProps = {
  /** Storefront `vertical_shell_v2`. Off renders nothing. */
  enabled: boolean;
  labels: VerticalChromeLabels | null;
  title: string;
  backHref: string;
  vendorName?: string | null;
};

function vendorMarkAria(template: string, vendor: string): string {
  return template.replace("{vendor}", vendor);
}

/**
 * Optional v2 chrome for the product page. Flag off renders null so the
 * existing PDP markup is unchanged.
 */
export function ProductVerticalChrome({
  enabled,
  labels,
  title,
  backHref,
  vendorName,
}: ProductVerticalChromeProps) {
  if (!enabled || !labels) {
    return null;
  }

  const vendor = vendorName?.trim() || undefined;

  return (
    <div data-testid="product-vertical-chrome">
      <VerticalChrome
        placement="flow"
        titleAs="p"
        title={title}
        backHref={backHref}
        backLabel={labels.back}
        vendorName={vendor}
        vendorMarkAria={vendor ? vendorMarkAria(labels.vendorMarkAria, vendor) : undefined}
      />
      <p
        className={`m-0 px-3 py-2 text-center text-xs text-text ${glassClass("strip")}`}
        data-testid="product-vertical-trust"
      >
        {labels.trustStrip}
      </p>
    </div>
  );
}
