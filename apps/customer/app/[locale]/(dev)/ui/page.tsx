import { CardsSection } from "./_sections/cards";
import { DesignV2Section } from "./_sections/design-v2";
import { FormsSection } from "./_sections/forms";
import { MediaSection } from "./_sections/media";
import { NavSection } from "./_sections/nav";
import { OverlaysSection } from "./_sections/overlays";
import { StatesSection } from "./_sections/states";
import bemMessages from "./ui-preview.messages.bem.json";
import previewMessages from "./ui-preview.messages.json";
import nyaMessages from "./ui-preview.messages.nya.json";

const SECTION_ENTRIES = [
  { id: "design-v2", labelKey: "designV2" as const },
  { id: "forms", labelKey: "forms" as const },
  { id: "cards", labelKey: "cards" as const },
  { id: "overlays", labelKey: "overlays" as const },
  { id: "states", labelKey: "states" as const },
  { id: "nav", labelKey: "nav" as const },
  { id: "media", labelKey: "media" as const },
] as const;

type LocaleCopy = typeof previewMessages;

function loadUiPreviewCopy(locale: string): LocaleCopy {
  if (locale === "bem") {
    return {
      ...previewMessages,
      ...bemMessages,
      sections: { ...previewMessages.sections, ...bemMessages.sections },
    };
  }
  if (locale === "nya") {
    return {
      ...previewMessages,
      ...nyaMessages,
      sections: { ...previewMessages.sections, ...nyaMessages.sections },
    };
  }
  return previewMessages;
}

type PageProps = {
  params: Promise<{ locale: string }>;
};

export default async function UiPreviewPage({ params }: PageProps) {
  const { locale } = await params;
  const copy = loadUiPreviewCopy(locale);
  const sections = copy.sections;

  return (
    <main
      id="ui-preview-main"
      className="mx-auto flex min-w-0 max-w-3xl flex-col gap-10 overflow-x-hidden px-4 py-6"
    >
      <header className="flex flex-col gap-2 border-b border-border pb-6">
        <p className="text-sm font-medium uppercase tracking-wide text-text-3">{copy.badge}</p>
        <h1 className="font-display text-3xl text-display-ink">{copy.title}</h1>
        <p className="text-text-2">{copy.description}</p>
        <nav aria-label={copy.sectionIndexAria} className="mt-2">
          <ul className="flex flex-wrap gap-2">
            {SECTION_ENTRIES.map((section) => (
              <li key={section.id}>
                <a
                  href={`#${section.id}`}
                  className="inline-flex min-h-11 items-center rounded-pill border border-border bg-surface px-3 text-sm font-medium text-primary hover:bg-primary-tint focus-visible:outline-none focus-visible:shadow-focusRing"
                >
                  {sections[section.labelKey]}
                </a>
              </li>
            ))}
          </ul>
        </nav>
      </header>

      <DesignV2Section />
      <FormsSection />
      <CardsSection />
      <OverlaysSection />
      <StatesSection />
      <NavSection />
      <MediaSection />
    </main>
  );
}
