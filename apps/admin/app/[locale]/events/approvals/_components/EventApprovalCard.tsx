import { formatK } from "@vergeo/i18n";
import { CloudinaryImage } from "@vergeo/ui/src/media/cloudinary-image";
import { useLocale, useTranslations } from "next-intl";

import { adminPrimaryButtonClass } from "../../../_components/admin-primary-button";
import { AdminStatusPill } from "../../../_components/admin-status-pill";

import type { EventApproval } from "../../_components/api";

const DATES_OPEN = 10;

type EventApprovalCardProps = {
  event: EventApproval;
  onApprove: () => void;
  onSendBack: () => void;
};

/** Everything the public would see, so the decision can be made from this card alone. */
export function EventApprovalCard({ event, onApprove, onSendBack }: EventApprovalCardProps) {
  const t = useTranslations("admin.events.approvals");
  const locale = useLocale();
  const when = new Intl.DateTimeFormat(locale, {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "Africa/Lusaka",
  });
  const price = (ngwee: number) => (ngwee === 0 ? t("free") : formatK(ngwee, { locale }));
  const place = [event.venue, event.landmark, event.city].filter(Boolean).join(", ");
  const dateLine = (date: EventApproval["dates"][number]) => {
    const starts = new Date(date.starts_at);
    const span = date.ends_at
      ? when.formatRange(starts, new Date(date.ends_at))
      : when.format(starts);
    return `${span} · ${t("places", { count: date.capacity })}`;
  };
  const laterDates = event.dates.slice(DATES_OPEN);
  const unseenDates = event.date_count - event.dates.length;

  return (
    <article className="space-y-4 rounded-xl border border-border bg-surface p-4">
      <header className="space-y-2">
        <div className="flex flex-wrap gap-2">
          <AdminStatusPill
            label={t(event.was_live ? "wasLive" : "newEvent")}
            tone={event.was_live ? "warning" : "info"}
          />
          {event.visibility === "private" ? <AdminStatusPill label={t("private")} /> : null}
        </div>
        <h2 className="break-words text-lg font-semibold text-text">{event.title}</h2>
        <p className="text-sm text-muted">
          {t("submitted", {
            organiser: event.organiser_name || t("unknownOrganiser"),
            date: when.format(new Date(event.submitted_at)),
          })}
        </p>
        {event.was_live ? <p className="text-sm text-text-2">{t("wasLiveBody")}</p> : null}
      </header>
      {event.images.length > 0 ? (
        <ul className="flex list-none gap-2 overflow-x-auto p-0" aria-label={t("photos")}>
          {event.images.map((image, index) => (
            <li key={image} className="w-40 shrink-0 overflow-hidden rounded-md">
              <CloudinaryImage
                publicId={image}
                alt={t("photo", { number: index + 1 })}
                width={320}
                ratio="16/9"
                className="size-full"
              />
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted">{t("noPhotos")}</p>
      )}
      <p className="whitespace-pre-line break-words text-sm text-text">
        {event.description || t("noDescription")}
      </p>
      <dl className="grid gap-4 text-sm sm:grid-cols-3">
        <div>
          <dt className="font-semibold text-text">{t("where")}</dt>
          <dd className="m-0 break-words text-text-2">{place || t("noPlace")}</dd>
          {event.lat !== null && event.lng !== null ? (
            <dd className="m-0">
              <a
                className="inline-flex min-h-11 items-center text-text underline"
                href={`https://www.google.com/maps/search/?api=1&query=${event.lat},${event.lng}`}
                target="_blank"
                rel="noreferrer"
              >
                {t("map")}
              </a>
            </dd>
          ) : null}
        </div>
        <div>
          <dt className="font-semibold text-text">{t("dates")}</dt>
          {event.dates.slice(0, DATES_OPEN).map((date, index) => (
            <dd key={index} className="m-0 text-text-2">
              {dateLine(date)}
            </dd>
          ))}
          {laterDates.length > 0 ? (
            <dd className="m-0">
              <details>
                <summary className="min-h-11 cursor-pointer py-3 text-text">
                  {t("moreDates", { count: laterDates.length })}
                </summary>
                <ul className="m-0 list-none p-0 text-text-2">
                  {laterDates.map((date, index) => (
                    <li key={index}>{dateLine(date)}</li>
                  ))}
                </ul>
              </details>
            </dd>
          ) : null}
          {unseenDates > 0 ? (
            <dd className="m-0 text-muted">{t("moreDates", { count: unseenDates })}</dd>
          ) : null}
        </div>
        <div>
          <dt className="font-semibold text-text">{t("tickets")}</dt>
          {event.ticket_types.map((type, index) => (
            <dd key={index} className="m-0 break-words text-text-2">
              {type.name}: {price(type.price_ngwee)}
              {type.early_bird_price_ngwee !== null
                ? ` · ${t("earlyBird", {
                    price: price(type.early_bird_price_ngwee),
                    until: type.early_bird_until
                      ? when.format(new Date(type.early_bird_until))
                      : "",
                  })}`
                : ""}
              {type.lowest_group_price_ngwee !== null
                ? ` · ${t("groupFrom", { price: price(type.lowest_group_price_ngwee) })}`
                : ""}
              {type.qty_cap !== null ? ` · ${t("limit", { count: type.qty_cap })}` : ""}
              {type.perks ? <span className="block text-muted">{type.perks}</span> : null}
            </dd>
          ))}
        </div>
        {event.age_restriction !== null ? (
          <div>
            <dt className="font-semibold text-text">{t("age")}</dt>
            <dd className="m-0 text-text-2">{t("ageFrom", { age: event.age_restriction })}</dd>
          </div>
        ) : null}
        {event.terms ? (
          <div className="sm:col-span-2">
            <dt className="font-semibold text-text">{t("terms")}</dt>
            <dd className="m-0 whitespace-pre-line break-words text-text-2">{event.terms}</dd>
          </div>
        ) : null}
      </dl>
      <div className="flex flex-wrap gap-3">
        <button type="button" className={adminPrimaryButtonClass} onClick={onApprove}>
          {t("approve.action")}
        </button>
        <button
          type="button"
          className="inline-flex min-h-11 items-center rounded-md border border-border px-5 text-sm font-medium text-text"
          onClick={onSendBack}
        >
          {t("sendBack.action")}
        </button>
      </div>
    </article>
  );
}
