"use client";

import { useTranslations } from "next-intl";

import { useVendorBusinessType } from "../../../../lib/use-vendor-business-type";
import { useVendorTypeViewsFlag } from "../../../../lib/vendor-type-views-context";

import type { VendorBusinessType } from "../../../../lib/vendor-business-type";
import { VendorEmptyState } from "../../_components/async-state";

type TypedSurface = "listings" | "orders" | "services" | "events" | "rfq" | "jobs";

type VendorTypeEmptyStateProps = {
  surface: TypedSurface;
  illustration?: React.ComponentProps<typeof VendorEmptyState>["illustration"];
  title: string;
  body: string;
  action?: React.ReactNode;
  children?: React.ReactNode;
  "data-testid"?: string;
};

export function VendorTypeEmptyState({
  surface,
  illustration,
  title,
  body,
  action,
  children,
  "data-testid": testId,
}: VendorTypeEmptyStateProps) {
  const flagOn = useVendorTypeViewsFlag();
  const type = useVendorBusinessType(flagOn);
  const t = useTranslations("vendor");

  let resolvedTitle = title;
  let resolvedBody = body;
  if (flagOn && type) {
    resolvedTitle = t(`typeEmpty.${surface}.${type}.title`);
    resolvedBody = t(`typeEmpty.${surface}.${type}.body`);
  }

  return (
    <VendorEmptyState
      illustration={illustration}
      title={resolvedTitle}
      body={resolvedBody}
      action={action}
      data-testid={testId}
    >
      {children}
    </VendorEmptyState>
  );
}
