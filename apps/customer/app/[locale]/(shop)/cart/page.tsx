import { PageHeader } from "@vergeo/ui/src/page-header";
import { setRequestLocale } from "next-intl/server";
import { Suspense } from "react";

import { buildPageMetadata } from "../../../../lib/page-title";
import { CartEmptyTrustList } from "../_components/cart/cart-empty-trust-list";
import { CartPageSkeleton } from "../_components/cart/cart-page-skeleton";
import { OnlinePaymentCopy } from "../_components/cart/cart-store";

import { CartPageLabelsSection } from "./_components/cart-page-labels-section";
import { resolveCartShellCopy } from "./_lib/build-cart-page-labels";

import type { Metadata } from "next";

export async function generateMetadata({
  params,
}: {
  params: Promise<{ locale: string }>;
}): Promise<Metadata> {
  const { locale } = await params;
  return buildPageMetadata(locale, "checkout", "cart.title", {
    index: false,
    follow: false,
  });
}

type CartPageProps = {
  params: Promise<{ locale: string }>;
};

export default async function CartPage({ params }: CartPageProps) {
  const { locale } = await params;
  setRequestLocale(locale);

  const { title, loading, trust, emptyTrust } = await resolveCartShellCopy(locale);

  return (
    <div className="mx-auto w-full max-w-lg pb-2 pt-3 sm:px-4 sm:pt-6 lg:max-w-5xl lg:pb-6">
      <PageHeader title={title} className="border-0 !pb-2" data-testid="cart-page-header" />
      <OnlinePaymentCopy>
        <p className="mb-4 font-body text-sm text-text" data-testid="cart-escrow-trust">
          {trust}
        </p>
      </OnlinePaymentCopy>
      <Suspense
        fallback={
          <CartPageSkeleton
            omitTitle
            loadingLabel={loading}
            trust={<CartEmptyTrustList labels={emptyTrust} />}
          />
        }
      >
        <CartPageLabelsSection locale={locale} />
      </Suspense>
    </div>
  );
}
