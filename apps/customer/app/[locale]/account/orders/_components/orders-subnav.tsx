import Link from "next/link";

type OrdersSubnavProps = {
  locale: string;
  active: "all" | "toPay";
  /** Checkouts waiting for payment. Always 0 while pay-later is off: then nothing is shown. */
  awaitingCount: number;
  labels: { aria: string; all: string; toPay: string };
};

const TAB_BASE = "inline-flex min-h-11 items-center rounded px-4 text-sm font-medium";

function tabClass(active: boolean): string {
  return `${TAB_BASE} ${
    active ? "bg-primary text-surface" : "border border-border bg-surface text-text hover:bg-bg-2"
  }`;
}

export function OrdersSubnav({ locale, active, awaitingCount, labels }: OrdersSubnavProps) {
  if (awaitingCount <= 0) {
    return null;
  }

  return (
    <nav className="mb-4 flex flex-wrap gap-2" aria-label={labels.aria} data-testid="orders-subnav">
      <Link
        href={`/${locale}/account/orders`}
        aria-current={active === "all" ? "page" : undefined}
        className={tabClass(active === "all")}
        data-testid="orders-tab-all"
      >
        {labels.all}
      </Link>
      <Link
        href={`/${locale}/account/orders/to-pay`}
        aria-current={active === "toPay" ? "page" : undefined}
        className={tabClass(active === "toPay")}
        data-testid="orders-tab-to-pay"
      >
        {labels.toPay}
        <span
          className="ml-2 rounded-full border border-current px-2 py-0.5 text-xs"
          data-testid="orders-tab-to-pay-badge"
        >
          {awaitingCount}
        </span>
      </Link>
    </nav>
  );
}
