import { loadNamespace, type Locale } from "@vergeo/i18n";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages } from "next-intl/server";

import { MARKETING_MAIN_SHELL_CLASS } from "../../../../../lib/marketing-main-shell";

import { numberedSteps } from "./numbered-steps";

import type { ReactNode } from "react";

export type LegalTranslator = {
  (key: string, values?: Record<string, string | number>): string;
  rich: (key: string, values: Record<string, (chunks: ReactNode) => ReactNode>) => ReactNode;
};

export async function getLegalTranslator(locale: string): Promise<LegalTranslator> {
  const baseMessages = await getMessages();
  const legalMessages = await loadNamespace(locale as Locale, "legal");
  const messages = {
    ...baseMessages,
    legal: legalMessages,
  } as AbstractIntlMessages;
  return createTranslator({
    locale,
    messages,
    namespace: "legal",
  }) as unknown as LegalTranslator;
}

export type LegalSection = {
  id: string;
  heading: ReactNode;
  body: ReactNode;
};

export type LegalShellProps = {
  title: ReactNode;
  updatedLabel: ReactNode;
  counselNote: ReactNode;
  tocLabel: ReactNode;
  sections: LegalSection[];
  afterSections?: ReactNode;
};

function SectionBody({ body }: { body: ReactNode }) {
  const steps = typeof body === "string" ? numberedSteps(body) : null;
  if (!steps) {
    return body;
  }

  return (
    <ol className="list-decimal space-y-2 pl-5">
      {steps.map((step) => (
        <li key={step}>{step}</li>
      ))}
    </ol>
  );
}

export function LegalShell({
  title,
  updatedLabel,
  counselNote,
  tocLabel,
  sections,
  afterSections,
}: LegalShellProps) {
  return (
    <main id="marketing-main" className={`${MARKETING_MAIN_SHELL_CLASS} min-w-0 max-w-6xl`}>
      <header className="mx-auto mb-6 max-w-3xl space-y-4 border-b border-border pb-6">
        <h1 className="font-display text-h1 font-bold text-display-ink">{title}</h1>
        <p className="text-sm text-text-2">{updatedLabel}</p>
        <aside
          className="rounded-lg border border-warning/30 bg-warning/10 px-4 py-3 text-sm text-text"
          role="note"
        >
          {counselNote}
        </aside>
      </header>

      {sections.length > 0 ? (
        <nav
          aria-label={typeof tocLabel === "string" ? tocLabel : undefined}
          className="mx-auto mb-6 max-w-3xl rounded-lg border border-border bg-surface p-4 lg:p-5"
        >
          <h2 className="mb-3 font-display text-body font-semibold text-text">{tocLabel}</h2>
          <ul className="flex flex-col gap-2 text-sm">
            {sections.map((section) => (
              <li key={section.id}>
                <a
                  className="inline-flex min-h-11 min-w-0 items-center rounded-sm px-1 text-primary underline-offset-2 hover:underline focus-visible:outline-none focus-visible:shadow-focusRing"
                  href={`#${section.id}`}
                >
                  {section.heading}
                </a>
              </li>
            ))}
          </ul>
        </nav>
      ) : null}

      <article className="mx-auto max-w-3xl space-y-6">
        {sections.map((section) => (
          <section key={section.id} id={section.id} className="scroll-mt-24 space-y-3">
            <h2 className="font-display text-h2 font-semibold text-display-ink">
              {section.heading}
            </h2>
            <div className="max-w-prose text-body leading-relaxed text-text">
              <SectionBody body={section.body} />
            </div>
          </section>
        ))}
        {afterSections}
      </article>
    </main>
  );
}
