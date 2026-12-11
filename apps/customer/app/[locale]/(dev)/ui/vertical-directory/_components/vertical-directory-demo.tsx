import { primaryAction } from "@vergeo/ui/src/primary-action";
import { BaseCard } from "@vergeo/ui/src/vertical-base-card";
import { VerticalShell } from "@vergeo/ui/src/vertical-shell";
import { VerticalShellV2 } from "@vergeo/ui/src/vertical-shell-v2";
import { VerticalStickyActionBar } from "@vergeo/ui/src/vertical-sticky-action-bar";

export type VerticalDirectoryDemoLabels = {
  back: string;
  trustStrip: string;
  vendorMarkAria: string;
  demoEyebrow: string;
  demoLead: string;
  sampleName: string;
  sampleDetail: string;
  sampleLandmark: string;
  contactHint: string;
  actionLabel: string;
};

type Props = {
  locale: string;
  chrome: "v1" | "v2";
  labels: VerticalDirectoryDemoLabels;
};

const SAMPLE_BRAND = { primary: "#0B5D45", accent: "#A4501C" } as const;

export function VerticalDirectoryDemo({ locale, chrome, labels }: Props) {
  const action = primaryAction(
    "directory",
    "directory_lead",
    { verticalShellV2: true },
    { verifiedBuyer: false, quantity: 1 },
  );
  const actionBar = (
    <VerticalStickyActionBar
      priceAriaLabel={labels.sampleName}
      actionLabel={labels.actionLabel}
      actionDisabled={action.disabled}
      actionHint={labels.contactHint}
    />
  );
  const body = (
    <>
      <p className="m-0 text-sm font-medium uppercase tracking-wide text-text-3">
        {labels.demoEyebrow}
      </p>
      <BaseCard title={labels.sampleName}>
        <p className="m-0">{labels.sampleDetail}</p>
        <p className="m-0 mt-2">{labels.sampleLandmark}</p>
      </BaseCard>
      <BaseCard title={labels.demoEyebrow}>
        <p className="m-0">{labels.demoLead}</p>
      </BaseCard>
    </>
  );

  if (chrome === "v1") {
    return (
      <div data-testid="vertical-directory-demo" data-chrome="v1">
        <VerticalShell actionBar={actionBar}>
          <h1 className="m-0 font-display text-2xl text-display-ink">{labels.sampleName}</h1>
          {body}
        </VerticalShell>
      </div>
    );
  }

  return (
    <div data-testid="vertical-directory-demo" data-chrome="v2">
      <VerticalShellV2
        title={labels.sampleName}
        backLabel={labels.back}
        backHref={`/${locale}/vendors`}
        vendorName={labels.sampleName}
        vendorMarkAria={labels.vendorMarkAria.replace("{vendor}", labels.sampleName)}
        brandTheme={SAMPLE_BRAND}
        trustLabel={labels.trustStrip}
        actionBar={actionBar}
      >
        {body}
      </VerticalShellV2>
    </div>
  );
}
