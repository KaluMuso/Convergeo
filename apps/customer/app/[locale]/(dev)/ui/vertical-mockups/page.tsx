/* eslint-disable @vergeo/no-hardcoded-strings -- dev-only vertical mockups index */
import Link from "next/link";

const SCREENS = [
  { href: "v2", label: "V2 Product", detail: "PDP, escrow panel, delivery cards" },
  { href: "v3", label: "V3 Service", detail: "Booking request, date + slot grid" },
  { href: "v4", label: "V4 Event", detail: "Ticket tiers, live QR trust panel" },
  { href: "v5", label: "V5 Supplies", detail: "Verified buyer, tier table, calculator" },
  { href: "v6", label: "V6 Directory", detail: "Shop profile, landmark, shop online grid" },
] as const;

type PageProps = {
  params: Promise<{ locale: string }>;
};

export default async function VerticalMockupsIndexPage({ params }: PageProps) {
  const { locale } = await params;

  return (
    <main className="mx-auto flex max-w-lg flex-col gap-6 px-4 py-8">
      <header className="flex flex-col gap-2">
        <p className="text-sm font-medium uppercase tracking-wide text-text-3">Dev only</p>
        <h1 className="font-display text-2xl text-display-ink">Vertical mockups v2–v6</h1>
        <p className="text-sm text-text-2">
          Approved Claude Design screens (360px). Flags stay off on live routes — preview harness
          only.
        </p>
      </header>
      <ul className="flex flex-col gap-3">
        {SCREENS.map((screen) => (
          <li key={screen.href}>
            <Link
              href={`/${locale}/ui/vertical-mockups/${screen.href}`}
              className="flex min-h-11 flex-col justify-center rounded-xl border border-border bg-surface px-4 py-3 hover:bg-primary-tint focus-visible:outline-none focus-visible:shadow-focusRing"
            >
              <span className="font-semibold text-primary">{screen.label}</span>
              <span className="text-sm text-text-2">{screen.detail}</span>
            </Link>
          </li>
        ))}
      </ul>
    </main>
  );
}
