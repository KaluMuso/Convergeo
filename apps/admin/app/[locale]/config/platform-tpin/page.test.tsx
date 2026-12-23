import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("@vergeo/i18n", () => ({
  LOCALES: ["en", "bem", "nya", "fr", "zh"],
}));

vi.mock("next-intl/server", () => ({
  setRequestLocale: vi.fn(),
}));

vi.mock("../../../../lib/admin-page-metadata", () => ({
  adminNavPageMetadata: vi.fn().mockResolvedValue({}),
}));

vi.mock("../_components/ConfigPageShell", () => ({
  ConfigPageShell: ({ children, titleKey }: { children: React.ReactNode; titleKey: string }) => (
    <div data-testid="config-shell" data-title={titleKey} className="min-w-0 overflow-x-hidden">
      {children}
    </div>
  ),
}));

vi.mock("../_components/PlatformTpinEditor", () => ({
  PlatformTpinEditor: () => <div data-testid="platform-tpin-editor-stub" />,
}));

import PlatformTpinConfigPage from "./page";

describe("platform-tpin config page", () => {
  it("mounts the TPIN editor inside the config shell", async () => {
    const html = renderToStaticMarkup(
      await PlatformTpinConfigPage({ params: Promise.resolve({ locale: "en" }) }),
    );
    expect(html).toContain('data-title="platformTpin.title"');
    expect(html).toContain("overflow-x-hidden");
    expect(html).toContain("platform-tpin-editor-stub");
  });
});
