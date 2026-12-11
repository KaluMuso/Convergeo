import { loadNamespace, type Locale } from "@vergeo/i18n";
import { notFound } from "next/navigation";

import {
  ServiceVerticalExperience,
  type ServiceExperienceItem,
  type ServiceExperienceLabels,
} from "../../../(shop)/_components/vertical-experience/services/service-vertical-experience";

import { verticalServicesDemoEnabled } from "./demo-gate";

import type { VerticalServiceCardSurface } from "@vergeo/ui/src/vertical-service-card";
import type { Metadata } from "next";

type PageProps = {
  params: Promise<{ locale: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

function one(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

function flagOn(value: string | undefined, fallback: boolean): boolean {
  if (value === "1" || value === "true") {
    return true;
  }
  if (value === "0" || value === "false") {
    return false;
  }
  return fallback;
}

function stringRecord(value: unknown): Record<string, string> {
  if (typeof value !== "object" || value === null) {
    return {};
  }
  const out: Record<string, string> = {};
  for (const [key, entry] of Object.entries(value)) {
    if (typeof entry === "string") {
      out[key] = entry;
    }
  }
  return out;
}

function pick(record: Record<string, string>, key: string): string {
  return record[key] ?? key;
}

function labelsFrom(record: Record<string, string>): ServiceExperienceLabels {
  return {
    browseTitle: pick(record, "browseTitle"),
    browseLead: pick(record, "browseLead"),
    detailBack: pick(record, "detailBack"),
    fromPrice: pick(record, "fromPrice"),
    askQuote: pick(record, "askQuote"),
    free: pick(record, "free"),
    providerLabel: pick(record, "providerLabel"),
    areaLabel: pick(record, "areaLabel"),
    about: pick(record, "about"),
    included: pick(record, "included"),
    includeMarker: pick(record, "includeMarker"),
    howItWorks: pick(record, "howItWorks"),
    howStep1: pick(record, "howStep1"),
    howStep2: pick(record, "howStep2"),
    howStep3: pick(record, "howStep3"),
    escrow: pick(record, "escrow"),
    priceAria: pick(record, "priceAria"),
    comingSoonBody: pick(record, "comingSoonBody"),
    empty: pick(record, "empty"),
    viewService: pick(record, "viewService"),
  };
}

function demoHref(locale: string, query: Record<string, string>): string {
  return `/${locale}/ui/vertical-services?${new URLSearchParams(query).toString()}`;
}

function sampleItems(
  locale: string,
  copy: Record<string, string>,
  surface: "before" | "after",
  shot: boolean,
): ServiceExperienceItem[] {
  const shared: Record<string, string> = {
    surface,
    view: "detail",
    shell: "1",
    live: "1",
  };
  if (shot) {
    shared.shot = "1";
  }
  const media = (
    <div
      aria-hidden
      className="h-full w-full bg-gradient-to-br from-primary/15 via-surface to-primary/5"
    />
  );
  return [
    {
      id: "braids",
      href: demoHref(locale, { ...shared, id: "braids" }),
      title: pick(copy, "sample1Title"),
      providerName: pick(copy, "sample1Provider"),
      area: pick(copy, "sample1Area"),
      fromPriceNgwee: 35_000,
      badges: [{ label: pick(copy, "sample1Badge") }],
      about: pick(copy, "sample1About"),
      includes: [
        pick(copy, "sample1Include1"),
        pick(copy, "sample1Include2"),
        pick(copy, "sample1Include3"),
      ],
      media,
    },
    {
      id: "plumb",
      href: demoHref(locale, { ...shared, id: "plumb" }),
      title: pick(copy, "sample2Title"),
      providerName: pick(copy, "sample2Provider"),
      area: pick(copy, "sample2Area"),
      fromPriceNgwee: null,
      badges: [{ label: pick(copy, "sample2Badge") }],
      about: pick(copy, "sample2About"),
    },
  ];
}

export async function generateMetadata({ params }: PageProps): Promise<Metadata> {
  const { locale } = await params;
  const messages = await loadNamespace(locale as Locale, "verticals");
  const v3 = stringRecord(messages.v3);
  return {
    title: pick(v3, "demoTitle"),
    robots: { index: false, follow: false },
  };
}

export default async function VerticalServicesPreviewPage({ params, searchParams }: PageProps) {
  if (!verticalServicesDemoEnabled()) {
    notFound();
  }

  const { locale } = await params;
  const query = await searchParams;
  const messages = await loadNamespace(locale as Locale, "verticals");
  const services = stringRecord(messages.services);
  const v3 = stringRecord(messages.v3);
  const primaryLabels = stringRecord(messages.primaryAction);

  const surface: VerticalServiceCardSurface = one(query.surface) === "before" ? "classic" : "glass";
  const mode = one(query.view) === "detail" ? "detail" : "browse";
  const shot = one(query.shot) === "1";
  const surfaceKey = surface === "classic" ? "before" : "after";
  const items = sampleItems(locale, v3, surfaceKey, shot);
  const focusId = one(query.id) === "plumb" ? "plumb" : "braids";

  const browseHref = demoHref(locale, {
    surface: surfaceKey,
    view: "browse",
    shell: flagOn(one(query.shell), true) ? "1" : "0",
    live: flagOn(one(query.live), false) ? "1" : "0",
    ...(shot ? { shot: "1" } : {}),
  });

  return (
    <main>
      <ServiceVerticalExperience
        mode={mode}
        surface={surface}
        labels={labelsFrom(services)}
        primaryLabels={primaryLabels}
        items={items}
        focusId={focusId}
        flags={{
          verticalShellV2: flagOn(one(query.shell), true),
          servicesLive: flagOn(one(query.live), false),
        }}
        backHref={mode === "detail" ? browseHref : undefined}
      />
      {shot ? null : (
        <nav
          aria-label={pick(v3, "demoTitle")}
          className="mx-auto flex w-full max-w-lg flex-col gap-2 px-4 py-6"
        >
          <p className="m-0 text-sm text-text-2">{pick(v3, "demoLead")}</p>
          <ul className="m-0 flex list-none flex-col gap-2 p-0">
            {(
              [
                ["before", "browse", "0", pick(v3, "beforeBrowse")],
                ["after", "browse", "1", pick(v3, "afterBrowse")],
                ["before", "detail", "0", pick(v3, "beforeDetail")],
                ["after", "detail", "1", pick(v3, "afterDetail")],
                ["after", "detail", "0", pick(v3, "comingSoonDetail")],
              ] as const
            ).map(([surfaceName, view, live, label]) => (
              <li key={`${surfaceName}-${view}-${live}`}>
                <a
                  href={demoHref(locale, {
                    surface: surfaceName,
                    view,
                    shell: "1",
                    live,
                    ...(view === "detail" ? { id: "braids" } : {}),
                  })}
                  className="inline-flex min-h-11 items-center text-sm font-semibold text-primary underline-offset-4 hover:underline"
                >
                  {label}
                </a>
              </li>
            ))}
          </ul>
        </nav>
      )}
    </main>
  );
}
