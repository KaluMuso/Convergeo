import { primaryAction } from "@vergeo/ui/src/primary-action";
import { BaseCard } from "@vergeo/ui/src/vertical-base-card";
import { VerticalShell } from "@vergeo/ui/src/vertical-shell";
import { VerticalShellV2 } from "@vergeo/ui/src/vertical-shell-v2";
import { VerticalStickyActionBar } from "@vergeo/ui/src/vertical-sticky-action-bar";

export type VerticalProductsDemoLabels = {
  back: string;
  trustStrip: string;
  vendorMarkAria: string;
  demoEyebrow: string;
  demoLead: string;
  sampleName: string;
  sampleVendor: string;
  sampleDetail: string;
  priceAria: string;
  payWith: string;
  actionLabel: string;
};

type Props = {
  locale: string;
  /** `v1` is the shell before the black chrome. `v2` is the approved bar. */
  chrome: "v1" | "v2";
  labels: VerticalProductsDemoLabels;
};

const SAMPLE_PRICE_NGWEE = 89_900;
const SAMPLE_BRAND = { primary: "#C2410C", accent: "#1D4ED8" } as const;

export function VerticalProductsDemo({ locale, chrome, labels }: Props) {
  const action = primaryAction(
    "products",
    "buy_now",
    { verticalShellV2: true },
    { verifiedBuyer: false, quantity: 1 },
  );
  const actionBar = (
    <VerticalStickyActionBar
      priceNgwee={SAMPLE_PRICE_NGWEE}
      priceAriaLabel={labels.priceAria}
      actionLabel={labels.actionLabel}
      actionDisabled={action.disabled}
    />
  );
  const body = (
    <>
      <p className="m-0 text-sm font-medium uppercase tracking-wide text-text-3">
        {labels.demoEyebrow}
      </p>
      <BaseCard title={labels.sampleName}>
        <p className="m-0">{labels.sampleDetail}</p>
        <p className="m-0 mt-2">{labels.payWith}</p>
      </BaseCard>
      <BaseCard title={labels.sampleVendor}>
        <p className="m-0">{labels.demoLead}</p>
      </BaseCard>
    </>
  );

  if (chrome === "v1") {
    return (
      <div data-testid="vertical-products-demo" data-chrome="v1">
        <VerticalShell actionBar={actionBar}>
          <h1 className="m-0 font-display text-2xl text-display-ink">{labels.sampleName}</h1>
          {body}
        </VerticalShell>
      </div>
    );
  }

  return (
    <div data-testid="vertical-products-demo" data-chrome="v2">
      <VerticalShellV2
        title={labels.sampleName}
        backLabel={labels.back}
        backHref={`/${locale}`}
        vendorName={labels.sampleVendor}
        vendorMarkAria={labels.vendorMarkAria.replace("{vendor}", labels.sampleVendor)}
        brandTheme={SAMPLE_BRAND}
        trustLabel={labels.trustStrip}
        actionBar={actionBar}
      >
        {body}
      </VerticalShellV2>
    </div>
  );
}
