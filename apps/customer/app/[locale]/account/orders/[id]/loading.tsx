import Link from "next/link";
import { getLocale } from "next-intl/server";

import { OrderDetailPageSkeleton } from "./_components/order-detail-page-skeleton";
import { resolveOrderDetailShellCopy } from "./_lib/build-order-detail-shell-copy";

/** Light loading shell while the order segment resolves (same idea as cart). */
export default async function OrderDetailLoading() {
  const locale = await getLocale();
  const { back, loading } = await resolveOrderDetailShellCopy(locale);

  return (
    <div className="mx-auto w-full max-w-3xl px-4 py-6 lg:max-w-6xl">
      <Link
        href={`/${locale}/account/orders`}
        className="mb-4 inline-flex min-h-11 items-center text-sm font-medium text-primary"
      >
        {back}
      </Link>
      <OrderDetailPageSkeleton loadingLabel={loading} />
    </div>
  );
}
