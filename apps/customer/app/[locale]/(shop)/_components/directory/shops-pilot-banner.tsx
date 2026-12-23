type ShopsPilotBannerProps = {
  text: string;
};

/** Solid chrome (no glass) pilot reassurance strip for the shops index. */
export function ShopsPilotBanner({ text }: ShopsPilotBannerProps) {
  return (
    <p
      data-testid="shops-pilot-banner"
      className="rounded-lg border border-border bg-bg px-3 py-2.5 text-center text-xs font-medium leading-snug text-text sm:text-left sm:text-sm"
    >
      {text}
    </p>
  );
}
