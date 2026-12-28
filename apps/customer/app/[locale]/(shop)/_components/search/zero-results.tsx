import { LinkButton } from "@vergeo/ui/src/link-button";
import Link from "next/link";

export type CategorySuggestion = {
  key: string;
  href: string;
  label: string;
};

export type ZeroResultsLabels = {
  title: string;
  /** Short explanation under the title (spelling hint / what was searched). */
  body?: string;
  /** Shown with `resetHref` when a tab or filters narrowed the search to nothing. */
  resetLabel?: string;
  resetHref?: string;
  suggestionsTitle: string;
  categoriesTitle: string;
  suggestionTerms: string[];
  categories: CategorySuggestion[];
  askVergeoTitle: string;
  askVergeoTeaser: string;
  askVergeoSlotLabel: string;
};

export type ZeroResultsProps = {
  query: string;
  locale: string;
  labels: ZeroResultsLabels;
  showAskVergeo?: boolean;
};

export function ZeroResults({ query, locale, labels, showAskVergeo = true }: ZeroResultsProps) {
  return (
    <div className="space-y-6" data-testid="search-zero-results">
      <div className="rounded-lg border border-border bg-surface p-4 text-center">
        <p className="font-medium text-text">{labels.title}</p>
        {labels.body ? (
          <p className="mt-1 text-sm text-text-2" data-testid="search-zero-results-body">
            {labels.body}
          </p>
        ) : null}
        {labels.resetHref && labels.resetLabel ? (
          <LinkButton
            href={labels.resetHref}
            variant="secondary"
            className="mt-3 rounded-lg text-sm text-primary hover:border-primary"
            data-testid="search-zero-results-reset"
            LinkComponent={Link}
          >
            {labels.resetLabel}
          </LinkButton>
        ) : null}
      </div>

      {labels.suggestionTerms.length > 0 ? (
        <section aria-labelledby="search-suggestion-terms">
          <h2 id="search-suggestion-terms" className="mb-2 text-sm font-semibold text-text">
            {labels.suggestionsTitle}
          </h2>
          <ul className="flex flex-wrap gap-2">
            {labels.suggestionTerms.map((term) => (
              <li key={term}>
                <LinkButton
                  href={`/${locale}/search?q=${encodeURIComponent(term)}`}
                  variant="secondary"
                  className="rounded-pill bg-bg px-3 text-sm text-primary hover:border-primary"
                  LinkComponent={Link}
                >
                  {term}
                </LinkButton>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {labels.categories.length > 0 ? (
        <section aria-labelledby="search-category-suggestions">
          <h2 id="search-category-suggestions" className="mb-2 text-sm font-semibold text-text">
            {labels.categoriesTitle}
          </h2>
          <ul className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {labels.categories.map((category) => (
              <li key={category.key}>
                <LinkButton
                  href={category.href}
                  variant="secondary"
                  className="rounded-lg text-center text-sm hover:border-primary"
                  LinkComponent={Link}
                >
                  {category.label}
                </LinkButton>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {showAskVergeo ? (
        <section
          aria-labelledby="ask-vergeo-title"
          className="rounded-lg border border-dashed border-border bg-bg-2 p-4"
        >
          <h2 id="ask-vergeo-title" className="mb-1 font-display text-h3 text-display-ink">
            {labels.askVergeoTitle}
          </h2>
          <p className="mb-3 text-sm text-text-2">{labels.askVergeoTeaser}</p>
          <LinkButton
            id="ask-vergeo-slot"
            data-testid="ask-vergeo-slot"
            href={`/${locale}/ask?q=${encodeURIComponent(query)}`}
            aria-label={labels.askVergeoSlotLabel}
            variant="secondary"
            className="min-h-24 w-full text-center text-sm font-medium text-primary hover:border-primary"
            LinkComponent={Link}
          >
            {labels.askVergeoTitle}
          </LinkButton>
        </section>
      ) : null}
    </div>
  );
}
