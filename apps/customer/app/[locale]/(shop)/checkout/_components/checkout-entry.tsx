"use client";

import dynamic from "next/dynamic";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { resolveGroupParam, type SearchParams } from "../_lib/group-checkout";

import { CheckoutEntrySkeleton, type CheckoutEntrySkeletonLabels } from "./checkout-entry-skeleton";
import { GroupCheckoutLazy } from "./group-checkout-lazy";

import type { GroupCheckoutLabels } from "./group-checkout";
import type { CheckoutShellLabels } from "./step-fulfilment";

const CheckoutShell = dynamic(() => import("./step-fulfilment").then((mod) => mod.CheckoutShell), {
  ssr: false,
  loading: () => <div aria-hidden="true" className="min-h-48" />,
});

type Props = {
  locale: string;
  labels: CheckoutShellLabels;
  groupLabels: GroupCheckoutLabels;
};

function Switch({ locale, labels, groupLabels }: Props) {
  const params = useSearchParams();
  const query: SearchParams = {};
  for (const key of new Set(params.keys())) {
    const all = params.getAll(key);
    query[key] = all.length > 1 ? all : all[0];
  }
  const groupId = resolveGroupParam(query);
  if (groupId !== undefined) {
    return <GroupCheckoutLazy locale={locale} groupId={groupId} labels={groupLabels} />;
  }
  return <CheckoutShell locale={locale} labels={labels} />;
}

function entrySkeletonLabels(labels: CheckoutShellLabels): CheckoutEntrySkeletonLabels {
  return {
    pageTitle: labels.pageTitle,
    contact: {
      title: labels.contact.title,
      subtitle: labels.contact.subtitle,
      countryCode: labels.contact.countryCode,
      nationalNumber: labels.contact.nationalNumber,
      phonePlaceholder: labels.contact.phonePlaceholder,
    },
  };
}

/**
 * Reads ?group= on the client so the /checkout page itself stays statically
 * prerendered (reading searchParams on the server made the route dynamic and
 * regressed LCP). The Suspense fallback is the static skeleton, so the cart shell
 * only mounts once we know there is no group.
 */
export function CheckoutEntry(props: Props) {
  return (
    <Suspense fallback={<CheckoutEntrySkeleton labels={entrySkeletonLabels(props.labels)} />}>
      <Switch {...props} />
    </Suspense>
  );
}
