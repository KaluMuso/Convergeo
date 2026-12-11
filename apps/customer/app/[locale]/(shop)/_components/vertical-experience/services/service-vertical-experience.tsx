import { formatK } from "@vergeo/i18n";
import { VerticalServiceCard } from "@vergeo/ui/src/vertical-service-card";
import { VerticalShell } from "@vergeo/ui/src/vertical-shell";
import { VerticalStickyActionBar } from "@vergeo/ui/src/vertical-sticky-action-bar";

import {
  serviceActionLabel,
  serviceExperienceAction,
  type ServiceExperienceFlags,
} from "./service-experience-action";

import type { VerticalServiceCardSurface } from "@vergeo/ui/src/vertical-service-card";
import type { ReactNode } from "react";

export type ServiceExperienceMode = "browse" | "detail";

export type ServiceExperienceItem = {
  id: string;
  href?: string;
  title: string;
  providerName: string;
  area?: string;
  /** Integer ngwee, or null when the provider asks for a quote. */
  fromPriceNgwee: number | null;
  isFree?: boolean;
  badges?: readonly { label: string }[];
  about?: string;
  includes?: readonly string[];
  media?: ReactNode;
};

export type ServiceExperienceLabels = {
  browseTitle: string;
  browseLead: string;
  detailBack: string;
  fromPrice: string;
  askQuote: string;
  free: string;
  providerLabel: string;
  areaLabel: string;
  about: string;
  included: string;
  includeMarker: string;
  howItWorks: string;
  howStep1: string;
  howStep2: string;
  howStep3: string;
  escrow: string;
  priceAria: string;
  comingSoonBody: string;
  empty: string;
  viewService: string;
};

export type ServiceVerticalExperienceProps = {
  mode: ServiceExperienceMode;
  surface?: VerticalServiceCardSurface;
  labels: ServiceExperienceLabels;
  /** `verticals.primaryAction` leaves (`book`, `comingSoon`, …). */
  primaryLabels: Record<string, string>;
  items: readonly ServiceExperienceItem[];
  /** Detail focus. Defaults to the first item. */
  focusId?: string;
  flags: ServiceExperienceFlags;
  backHref?: string;
};

function cx(...parts: Array<string | false | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

/** Full-bleed ink bar. Tokens only — `bg-display-ink` / `text-surface`, never a raw black. */
const INK_HEADER = "sticky top-0 z-30 -mx-4 -mt-4 bg-display-ink px-4 pb-4 pt-4 text-surface";

const CLASSIC_HEADER = "-mt-4 border-b border-border pb-4 pt-4";

/**
 * Bottom clearance used by VerticalShell when the sticky bar is mounted.
 * Repeated here so customer Tailwind (which does not scan packages/ui) emits it.
 */
const ACTION_CLEARANCE = "pb-[calc(5.5rem+env(safe-area-inset-bottom,0px))]";

/** Disabled-button utilities from VerticalStickyActionBar, scanned from this app. */
const ACTION_BAR_SCAN =
  "pb-[env(safe-area-inset-bottom,0px)] disabled:cursor-not-allowed disabled:bg-text-3 disabled:text-surface";

function priceLine(item: ServiceExperienceItem, labels: ServiceExperienceLabels): string {
  if (item.isFree) {
    return labels.free;
  }
  if (item.fromPriceNgwee !== null) {
    return `${labels.fromPrice} ${formatK(item.fromPriceNgwee)}`;
  }
  return labels.askQuote;
}

function headerPriceNgwee(item: ServiceExperienceItem): number | undefined {
  if (item.isFree || item.fromPriceNgwee === null) {
    return undefined;
  }
  return item.fromPriceNgwee;
}

/**
 * Services browse and detail on the shared vertical shell.
 * V2 chrome is not in this tree, so the header is a local ink bar on the V1 shell.
 */
export function ServiceVerticalExperience({
  mode,
  surface = "glass",
  labels,
  primaryLabels,
  items,
  focusId,
  flags,
  backHref,
}: ServiceVerticalExperienceProps) {
  const ink = surface === "glass";
  const action = serviceExperienceAction(flags);
  const actionLabel = serviceActionLabel(action, primaryLabels);
  const focus = items.find((item) => item.id === focusId) ?? items[0];
  const showBar = mode === "detail" && focus !== undefined;

  return (
    <div data-testid="vertical-service-experience" data-mode={mode} data-surface={surface}>
      <VerticalShell
        contentClassName={showBar ? ACTION_CLEARANCE : undefined}
        actionBar={
          showBar && focus ? (
            <VerticalStickyActionBar
              className={ACTION_BAR_SCAN}
              priceNgwee={headerPriceNgwee(focus)}
              priceAriaLabel={labels.priceAria}
              actionLabel={actionLabel}
              actionDisabled={action.disabled}
            />
          ) : undefined
        }
      >
        <header
          className={ink ? INK_HEADER : CLASSIC_HEADER}
          data-testid="service-chrome-header"
          data-chrome={ink ? "ink" : "classic"}
        >
          {mode === "detail" && backHref ? (
            <a
              href={backHref}
              className={cx(
                "inline-flex min-h-11 items-center text-sm font-semibold underline-offset-4 hover:underline",
                ink ? "text-surface" : "text-primary",
              )}
            >
              {labels.detailBack}
            </a>
          ) : null}
          <h1
            className={cx(
              "m-0 font-display text-2xl leading-tight",
              ink ? "text-surface" : "text-display-ink",
            )}
          >
            {mode === "detail" && focus ? focus.title : labels.browseTitle}
          </h1>
          {mode === "browse" ? (
            <p className={cx("m-0 mt-1 text-sm", ink ? "text-surface/90" : "text-text-2")}>
              {labels.browseLead}
            </p>
          ) : focus ? (
            <div
              className={cx(
                "mt-2 flex flex-col gap-1 text-sm",
                ink ? "text-surface/90" : "text-text-2",
              )}
            >
              <p className="m-0">
                <span className="sr-only">{labels.providerLabel} </span>
                {focus.providerName}
              </p>
              {focus.area ? (
                <p className="m-0">
                  <span className="sr-only">{labels.areaLabel} </span>
                  {focus.area}
                </p>
              ) : null}
              <p className={cx("m-0 font-semibold", ink ? "text-surface" : "text-text")}>
                {priceLine(focus, labels)}
              </p>
            </div>
          ) : null}
        </header>

        {action.kind === "coming_soon" ? (
          <p className="m-0 text-sm text-text-2" data-testid="service-coming-soon">
            {labels.comingSoonBody}
          </p>
        ) : null}

        {mode === "browse" ? (
          items.length > 0 ? (
            <ul className="m-0 flex list-none flex-col gap-3 p-0" data-testid="service-browse-list">
              {items.map((item) => (
                <li key={item.id}>
                  <VerticalServiceCard
                    surface={surface}
                    href={item.href}
                    title={item.title}
                    providerName={item.providerName}
                    providerLabel={labels.providerLabel}
                    area={item.area}
                    areaLabel={labels.areaLabel}
                    badges={item.badges}
                    fromPriceNgwee={item.fromPriceNgwee}
                    fromPriceLabel={labels.fromPrice}
                    quoteLabel={labels.askQuote}
                    freeLabel={labels.free}
                    isFree={item.isFree}
                    viewLabel={labels.viewService}
                    media={item.media}
                  />
                </li>
              ))}
            </ul>
          ) : (
            <VerticalServiceCard surface={surface} title={labels.empty} heading="h2" />
          )
        ) : focus ? (
          <div className="flex flex-col gap-3">
            {focus.about ? (
              <VerticalServiceCard
                surface={surface}
                title={labels.about}
                heading="h2"
                data-testid="service-about"
              >
                <p className="m-0">{focus.about}</p>
              </VerticalServiceCard>
            ) : null}
            {focus.includes && focus.includes.length > 0 ? (
              <VerticalServiceCard
                surface={surface}
                title={labels.included}
                heading="h2"
                data-testid="service-included"
              >
                <ul className="m-0 flex list-none flex-col gap-2 p-0">
                  {focus.includes.map((line) => (
                    <li key={line} className="flex items-start gap-2">
                      <span aria-hidden="true">{labels.includeMarker}</span>
                      <span>{line}</span>
                    </li>
                  ))}
                </ul>
              </VerticalServiceCard>
            ) : null}
            <VerticalServiceCard
              surface={surface}
              title={labels.howItWorks}
              heading="h2"
              data-testid="service-how"
            >
              <p className="m-0 font-medium text-text">{labels.escrow}</p>
              <ol className="m-0 mt-2 flex list-none flex-col gap-2 p-0">
                {[labels.howStep1, labels.howStep2, labels.howStep3].map((step, index) => (
                  <li key={step} className="flex items-start gap-2">
                    <span className="font-semibold text-text" aria-hidden="true">
                      {index + 1}
                    </span>
                    <span>{step}</span>
                  </li>
                ))}
              </ol>
            </VerticalServiceCard>
          </div>
        ) : (
          <VerticalServiceCard surface={surface} title={labels.empty} heading="h2" />
        )}
      </VerticalShell>
    </div>
  );
}
