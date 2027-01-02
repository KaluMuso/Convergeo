import { chromeClass } from "@vergeo/ui/src/chrome";

import { BrandLogo } from "../../../../../customer/app/[locale]/(shop)/_components/brand-logo";

import type { ReactNode } from "react";

type VendorAuthChromeProps = {
  appName: string;
  children: ReactNode;
};

/**
 * Vendor sign-in/up chrome: frosted header (glass tokens), solid form panel.
 */
export function VendorAuthChrome({ appName, children }: VendorAuthChromeProps) {
  return (
    <div className="flex min-h-dvh flex-col bg-bg">
      <header
        className={`sticky top-0 z-40 flex items-center justify-center px-4 py-6 ${chromeClass("top")}`}
      >
        <BrandLogo appName={appName} className="text-current" />
      </header>
      <main className="mx-auto flex w-full max-w-[360px] flex-1 flex-col px-4 pb-8">
        <div className="motion-rise rounded-lg border border-border bg-surface p-5 shadow-2 sm:p-6">
          {children}
        </div>
      </main>
    </div>
  );
}
