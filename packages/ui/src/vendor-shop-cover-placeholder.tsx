import { SpotIllustration } from "./spot-illustrations";

export type VendorShopCoverPlaceholderProps = {
  /** Accessible description of the decorative shop cover. */
  label: string;
  className?: string;
};

function mergeClasses(...classes: Array<string | false | undefined>): string {
  return classes.filter(Boolean).join(" ");
}

/**
 * Branded fallback when a vendor storefront has no cover/banner image.
 */
export function VendorShopCoverPlaceholder({ label, className }: VendorShopCoverPlaceholderProps) {
  return (
    <div
      className={mergeClasses(
        "flex h-full w-full items-center justify-center bg-bg-2 text-text-3",
        className,
      )}
      role="img"
      aria-label={label}
      data-testid="vendor-shop-cover-placeholder"
    >
      <SpotIllustration id="welcome-shop" className="h-14 w-auto opacity-90" />
    </div>
  );
}
