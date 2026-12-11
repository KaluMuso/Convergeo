/* eslint-disable @vergeo/no-hardcoded-strings -- dev-only approved vertical mockups v2–v6 */
"use client";

import { formatK } from "@vergeo/i18n";
import {
  VerticalBaseCard,
  VerticalChromeActionBar,
  VerticalMockupBrand,
  VerticalMockupHero,
  VerticalMockupSheet,
  VerticalTrustPanel,
} from "@vergeo/ui/src/vertical-mockup-chrome";
import { useMemo, useState } from "react";

const HERO = "/images/hero/marketplace-640.webp";
const ESCROW_GUARD =
  "Mobile money and cards are held in escrow; cash on delivery stays available on eligible orders. Pilot checkout is COD-only.";

function SellerAvatar({ initials, ring = true }: { initials: string; ring?: boolean }) {
  return (
    <span
      className={[
        "inline-flex size-12 items-center justify-center rounded-full bg-primary text-sm font-semibold text-[var(--primary-btn-fg)]",
        ring ? "ring-4 ring-surface" : "",
      ].join(" ")}
      aria-hidden
    >
      {initials}
    </span>
  );
}

function Chip({
  label,
  selected,
  onSelect,
}: {
  label: string;
  selected?: boolean;
  onSelect?: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onSelect}
      className={[
        "inline-flex min-h-11 items-center rounded-pill border px-4 text-sm font-medium",
        selected
          ? "border-primary bg-primary text-[var(--primary-btn-fg)]"
          : "border-border bg-surface text-text-2",
      ].join(" ")}
    >
      {label}
    </button>
  );
}

export function ProductMockupV2() {
  const [variant, setVariant] = useState("128 GB");
  const priceNgwee = 239_000;

  return (
    <VerticalMockupBrand brand={{ primary: "#0B7A53", accent: "#A4501C" }}>
      <Box className="min-h-dvh bg-bg pb-[calc(5.5rem+env(safe-area-inset-bottom))]">
        <VerticalMockupHero
          imageSrc={HERO}
          imageAlt="Samsung Galaxy A15 product photos"
          counter="1/5"
        />
        <div className="mx-auto w-full max-w-lg px-0">
          <VerticalMockupSheet>
            <Box className="flex flex-col gap-4">
              <Box className="flex items-center gap-3">
                <SellerAvatar initials="MK" />
                <Box className="min-w-0 flex-1">
                  <p className="m-0 text-sm text-text-2">Verified seller · Kabulonga</p>
                  <button type="button" className="text-sm font-semibold text-primary">
                    Visit shop
                  </button>
                </Box>
              </Box>
              <Box>
                <h1 className="font-display text-xl text-display-ink">Samsung Galaxy A15</h1>
                <p className="mt-1 text-h3 font-semibold text-price">{formatK(priceNgwee)}</p>
                <p className="mt-1 text-sm text-text-2">3 sellers · from K2,390</p>
              </Box>
              <Box className="flex flex-wrap gap-2">
                {["64 GB", "128 GB", "256 GB"].map((v) => (
                  <Chip key={v} label={v} selected={variant === v} onSelect={() => setVariant(v)} />
                ))}
              </Box>
              <VerticalTrustPanel
                title="You paid → Held by Convergeo → Released"
                body="Faulty or wrong? Report within 48 hours."
                guardNote={ESCROW_GUARD}
              />
              <Box className="grid gap-3 sm:grid-cols-2">
                <VerticalBaseCard title="Lusaka delivery">Fee shown at checkout</VerticalBaseCard>
                <VerticalBaseCard title="Collect from shop">Free · QR or PIN</VerticalBaseCard>
              </Box>
            </Box>
          </VerticalMockupSheet>
        </div>
        <VerticalChromeActionBar
          summary={
            <>
              <span className="font-medium text-panel-text">{variant} · In stock</span>
              <span className="text-panel-muted">{formatK(priceNgwee)}</span>
            </>
          }
          primaryLabel="Add to cart"
        />
      </Box>
    </VerticalMockupBrand>
  );
}

export function ServiceMockupV3() {
  const [service, setService] = useState("braids");
  const [day, setDay] = useState("Sat 12");
  const [slot, setSlot] = useState("10:00");
  const priceNgwee = 35_000;

  const slots = [
    { time: "09:00", ok: true },
    { time: "10:00", ok: true },
    { time: "11:00", ok: false },
    { time: "12:00", ok: false },
    { time: "14:00", ok: true },
    { time: "15:30", ok: true },
  ];

  return (
    <VerticalMockupBrand brand={{ primary: "#9333EA", accent: "#C084FC" }}>
      <Box className="min-h-dvh bg-bg pb-[calc(5.5rem+env(safe-area-inset-bottom))]">
        <VerticalMockupHero
          imageSrc={HERO}
          imageAlt="Salon interior"
          pill={
            <span className="rounded-pill bg-panel px-3 py-1 text-micro font-semibold uppercase tracking-wide text-panel-text">
              Services
            </span>
          }
          avatar={<SellerAvatar initials="ZN" />}
        />
        <Box className="mx-auto w-full max-w-lg">
          <VerticalMockupSheet withAvatarOverlap>
            <Box className="flex flex-col gap-4">
              <Box>
                <h1 className="font-display text-xl text-display-ink">Zane&apos;s Hair Studio</h1>
                <p className="mt-1 text-sm text-text-2">Verified · Rhodes Park, near Arcades</p>
              </Box>
              <fieldset className="m-0 flex flex-col gap-2 border-0 p-0">
                <legend className="sr-only">Choose a service</legend>
                {[
                  {
                    id: "braids",
                    name: "Box braids (medium)",
                    duration: "About 4 hours",
                    price: 35000,
                  },
                  { id: "wash", name: "Wash & blow-dry", duration: "About 1 hour", price: 12000 },
                ].map((row) => (
                  <label
                    key={row.id}
                    className={[
                      "flex min-h-11 cursor-pointer items-center gap-3 rounded-xl border px-3 py-2",
                      service === row.id
                        ? "border-primary bg-primary-tint"
                        : "border-border bg-surface",
                    ].join(" ")}
                  >
                    <input
                      type="radio"
                      name="service"
                      className="size-5 accent-[var(--primary)]"
                      checked={service === row.id}
                      onChange={() => setService(row.id)}
                    />
                    <Box className="min-w-0 flex-1">
                      <span className="block text-sm font-medium text-display-ink">{row.name}</span>
                      <span className="text-xs text-text-3">{row.duration}</span>
                    </Box>
                    <span className="text-sm font-semibold text-price">{formatK(row.price)}</span>
                  </label>
                ))}
              </fieldset>
              <Box>
                <p className="mb-2 text-sm font-medium text-display-ink">Pick a day</p>
                <Box className="flex gap-2 overflow-x-auto pb-1">
                  {["Sat 12", "Sun 13", "Mon 14", "Tue 15", "Wed 16", "Thu 17"].map((d) => (
                    <Chip key={d} label={d} selected={day === d} onSelect={() => setDay(d)} />
                  ))}
                </Box>
              </Box>
              <Box>
                <p className="mb-2 text-sm font-medium text-display-ink">Time</p>
                <Box className="grid grid-cols-3 gap-2">
                  {slots.map((s) => (
                    <button
                      key={s.time}
                      type="button"
                      disabled={!s.ok}
                      onClick={() => s.ok && setSlot(s.time)}
                      className={[
                        "min-h-11 rounded-lg border text-sm font-medium",
                        !s.ok
                          ? "border-dashed border-border text-text-3 line-through"
                          : slot === s.time
                            ? "border-primary bg-primary text-[var(--primary-btn-fg)]"
                            : "border-border bg-surface text-text-2",
                      ].join(" ")}
                    >
                      {s.time}
                    </button>
                  ))}
                </Box>
              </Box>
              <VerticalTrustPanel title="No payment now. The salon confirms within 4 hours, or the slot opens again." />
            </Box>
          </VerticalMockupSheet>
        </Box>
        <VerticalChromeActionBar
          summary={
            <>
              <span className="text-panel-text">
                {day} · {slot}
              </span>
              <span className="text-panel-muted">{formatK(priceNgwee)}</span>
            </>
          }
          primaryLabel="Request booking"
        />
      </Box>
    </VerticalMockupBrand>
  );
}

export function EventMockupV4() {
  const [general, setGeneral] = useState(2);
  const [vip, setVip] = useState(0);
  const generalUnit = 20_000;
  const total = general * generalUnit + vip * 65_000;

  return (
    <VerticalMockupBrand brand={{ primary: "#DC2626", accent: "#F97316" }}>
      <Box className="min-h-dvh bg-bg pb-[calc(5.5rem+env(safe-area-inset-bottom))]">
        <VerticalMockupHero
          imageSrc={HERO}
          imageAlt="Copperbelt Music Fest poster"
          dateTile={{ month: "DEC", day: "19" }}
        />
        <Box className="mx-auto w-full max-w-lg">
          <VerticalMockupSheet>
            <Box className="flex flex-col gap-4">
              <Box>
                <h1 className="font-display text-xl text-display-ink">Copperbelt Music Fest</h1>
                <p className="mt-1 text-sm text-text-2">Sat 19 Dec · 18:00 · Show Grounds</p>
              </Box>
              <Box className="flex items-center gap-3">
                <SellerAvatar initials="EV" />
                <p className="m-0 text-sm text-text-2">Verified organiser</p>
              </Box>
              {[
                {
                  id: "gen",
                  label: "General",
                  price: generalUnit,
                  left: 120,
                  qty: general,
                  setQty: setGeneral,
                },
                { id: "vip", label: "VIP", price: 65_000, left: 8, qty: vip, setQty: setVip },
              ].map((tier) => (
                <VerticalBaseCard key={tier.id} title={`${tier.label} · ${formatK(tier.price)}`}>
                  <Box className="flex items-center justify-between gap-3">
                    <span className="text-sm text-text-2">{tier.left} left</span>
                    <Box className="flex items-center gap-2">
                      <button
                        type="button"
                        className="inline-flex size-11 items-center justify-center rounded-lg border border-border bg-surface text-lg"
                        aria-label={`Remove ${tier.label}`}
                        onClick={() => tier.setQty(Math.max(0, tier.qty - 1))}
                      >
                        −
                      </button>
                      <span className="min-w-8 text-center font-semibold">{tier.qty}</span>
                      <button
                        type="button"
                        className="inline-flex size-11 items-center justify-center rounded-lg border border-border bg-surface text-lg"
                        aria-label={`Add ${tier.label}`}
                        onClick={() => tier.setQty(tier.qty + 1)}
                      >
                        +
                      </button>
                    </Box>
                  </Box>
                </VerticalBaseCard>
              ))}
              <VerticalTrustPanel title="Live QR ticket. It refreshes on your phone, so a screenshot can't be resold." />
            </Box>
          </VerticalMockupSheet>
        </Box>
        <VerticalChromeActionBar
          summary={
            <span className="font-medium text-panel-text">
              {general > 0
                ? `${general} × General ${formatK(general * generalUnit)}`
                : "Select tickets"}
              {vip > 0 ? ` · ${vip} × VIP ${formatK(vip * 65_000)}` : ""}
            </span>
          }
          primaryLabel="Buy tickets"
          primaryDisabled={total <= 0}
        />
      </Box>
    </VerticalMockupBrand>
  );
}

export function SuppliesMockupV5({ verified = true }: { verified?: boolean }) {
  const [boxes, setBoxes] = useState(24);
  const unitNgwee = boxes >= 50 ? 37_000 : boxes >= 20 ? 39_500 : 42_000;
  const total = boxes * unitNgwee;
  const hint =
    boxes >= 50
      ? "You qualify for the 50+ tier."
      : boxes >= 20
        ? `Add ${50 - boxes} more boxes to pay K370 each`
        : `Add ${20 - boxes} more boxes to pay K395 each`;

  if (!verified) {
    return (
      <VerticalMockupBrand brand={{ primary: "#2563EB", accent: null }}>
        <Box className="flex min-h-dvh flex-col items-center justify-center gap-3 bg-bg px-6 text-center">
          <p className="text-sm text-text-2">
            Supplies mockup hidden from non-verified business buyers (404 in production).
          </p>
        </Box>
      </VerticalMockupBrand>
    );
  }

  return (
    <VerticalMockupBrand brand={{ primary: "#2563EB", accent: "#1D4ED8" }}>
      <Box className="min-h-dvh bg-bg pb-[calc(5.5rem+env(safe-area-inset-bottom))]">
        <VerticalMockupHero
          imageSrc={HERO}
          imageAlt="Office copy paper boxes"
          pill={
            <span className="rounded-pill bg-primary px-3 py-1 text-micro font-semibold text-[var(--primary-btn-fg)]">
              Verified business buyer
            </span>
          }
        />
        <Box className="mx-auto w-full max-w-lg">
          <VerticalMockupSheet>
            <Box className="flex flex-col gap-4">
              <p className="m-0 text-micro font-semibold uppercase tracking-wide text-text-3">
                Supplies · Office
              </p>
              <Box>
                <h1 className="font-display text-xl text-display-ink">A4 copy paper (5 reams)</h1>
                <p className="mt-1 text-sm text-text-2">Minimum order 5 boxes</p>
              </Box>
              <VerticalBaseCard title="Tier pricing">
                <table className="w-full text-left text-sm">
                  <tbody>
                    {[
                      { range: "5–19", price: "K420", highlight: false },
                      { range: "20–49", price: "K395", highlight: boxes >= 20 && boxes < 50 },
                      { range: "50+", price: "K370", highlight: boxes >= 50 },
                    ].map((row) => (
                      <tr
                        key={row.range}
                        className={row.highlight ? "rounded-lg bg-primary-tint font-semibold" : ""}
                      >
                        <td className="py-2 pr-2">{row.range} boxes</td>
                        <td className="py-2">{row.price}</td>
                        <td className="py-2 text-text-3">{row.highlight ? "Your price" : ""}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </VerticalBaseCard>
              <section className="rounded-xl border border-panel-border bg-panel px-4 py-4 text-panel-text">
                <label className="flex flex-col gap-2 text-sm font-semibold">
                  How many boxes?
                  <input
                    type="number"
                    min={5}
                    className="min-h-11 rounded-lg border border-panel-border bg-panel-2 px-3 text-panel-text"
                    value={boxes}
                    onChange={(e) => setBoxes(Math.max(5, Number(e.target.value) || 5))}
                  />
                </label>
                <p className="m-0 mt-3 text-sm">
                  {boxes} × {formatK(unitNgwee)} = {formatK(total)}
                </p>
                <p className="m-0 mt-2 text-xs text-panel-muted">{hint}</p>
              </section>
            </Box>
          </VerticalMockupSheet>
        </Box>
        <VerticalChromeActionBar
          summary={
            <>
              <span className="text-panel-text">{boxes} boxes</span>
              <span className="text-panel-muted">{formatK(total)}</span>
            </>
          }
          secondaryLabel="Request quote"
          primaryLabel={`Add ${boxes} boxes`}
        />
      </Box>
    </VerticalMockupBrand>
  );
}

export function DirectoryMockupV6() {
  const products = useMemo(() => ["Hammer drill", "Paint 20L", "PVC pipes", "Door handles"], []);

  return (
    <VerticalMockupBrand brand={{ primary: "#B45309", accent: "#D97706" }}>
      <Box className="min-h-dvh bg-bg pb-[calc(5.5rem+env(safe-area-inset-bottom))]">
        <VerticalMockupHero
          imageSrc={HERO}
          imageAlt="BuildRight shop front"
          avatar={<SellerAvatar initials="BR" />}
        />
        <Box className="mx-auto w-full max-w-lg">
          <VerticalMockupSheet withAvatarOverlap>
            <Box className="flex flex-col gap-4">
              <Box>
                <h1 className="font-display text-xl text-display-ink">BuildRight Hardware</h1>
                <p className="mt-1 text-sm text-text-2">Hardware · Chilenje South · Verified</p>
              </Box>
              <Box className="flex flex-wrap items-center gap-2">
                <span className="rounded-pill bg-success/15 px-3 py-1 text-sm font-medium text-success">
                  Open now
                </span>
                <span className="text-sm text-text-2">06:45–19:30 daily</span>
              </Box>
              <Box className="grid grid-cols-3 gap-2">
                {["Contact", "Directions", "Get a quote"].map((label) => (
                  <button
                    key={label}
                    type="button"
                    className="min-h-11 rounded-xl border border-border bg-surface px-2 text-sm font-medium text-primary"
                  >
                    {label}
                  </button>
                ))}
              </Box>
              <VerticalBaseCard title="Landmark">
                Opposite Chilenje market, blue gate next to the filling station
              </VerticalBaseCard>
              <Box>
                <p className="mb-2 text-sm font-medium text-display-ink">Shop online</p>
                <Box className="grid grid-cols-2 gap-2">
                  {products.map((name) => (
                    <Box
                      key={name}
                      className="rounded-xl border border-border bg-surface p-3 text-sm font-medium text-display-ink"
                    >
                      {name}
                    </Box>
                  ))}
                </Box>
                <button type="button" className="mt-2 text-sm font-semibold text-primary">
                  See all 24
                </button>
              </Box>
            </Box>
          </VerticalMockupSheet>
        </Box>
        <VerticalChromeActionBar
          summary={<span className="text-panel-text">BuildRight Hardware</span>}
          primaryLabel="Visit shop"
        />
      </Box>
    </VerticalMockupBrand>
  );
}

/** Lightweight div alias to keep JSX terse in mockup-only markup. */
function Box({ children, className }: { children: React.ReactNode; className?: string }) {
  return <div className={className}>{children}</div>;
}
