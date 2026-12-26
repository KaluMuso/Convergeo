import Link from "next/link";

type ShopsRecruitCardProps = {
  locale: string;
  title: string;
  body: string;
  feeNote: string;
  cta: string;
};

export function ShopsRecruitCard({ locale, title, body, feeNote, cta }: ShopsRecruitCardProps) {
  return (
    <article
      data-testid="shops-recruit-card"
      className="rounded-xl border border-border bg-surface p-4 shadow-sm sm:p-5"
    >
      <h2 className="m-0 font-display text-h3 font-semibold text-display-ink">{title}</h2>
      <p className="mt-2 text-sm leading-relaxed text-text-2">{body}</p>
      <p className="mt-2 text-sm text-text-2">{feeNote}</p>
      <Link
        href={`/${locale}/book-a-visit`}
        className="mt-4 inline-flex min-h-11 w-full items-center justify-center rounded-pill bg-primary px-5 text-sm font-semibold text-[var(--primary-btn-fg)] no-underline hover:bg-[var(--primary-btn-hover)] sm:w-auto"
      >
        {cta}
      </Link>
    </article>
  );
}
