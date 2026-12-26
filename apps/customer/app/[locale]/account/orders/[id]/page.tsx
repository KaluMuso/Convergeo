import { ApiError, apiErrorMessages } from "@vergeo/config";
import { formatK, loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import Link from "next/link";
import { notFound } from "next/navigation";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { buildPageMetadata } from "../../../../../lib/page-title";
import { CodTrustLine } from "../../../_components/cod-trust-line";
import { OrderYouSavedLine } from "../../../_components/order-you-saved-line";
import { AccountListBoundary } from "../../_components/account-list-boundary";
import { getAccountListSession } from "../../_components/account-list-server";
import { BuyAgain } from "../_components/buy-again";
import { buildBuyAgainLabels } from "../_components/buy-again-labels";
import { InvoiceLinkBlock } from "../_components/invoice-link";
import { LiveOrderRefresh } from "../_components/live-order-refresh";
import { OrderTimeline } from "../_components/order-timeline";
import {
  createOrdersApiClient,
  type CourierDelivery,
  type DoorPayment,
  type OrderDetail,
  type OrderItem,
  type OrderSummary,
} from "../_components/orders-api";
import { PickupCredentialsBlock } from "../_components/pickup-credentials";
import { readyStageCopy } from "../_components/ready-stage";

import { ConfirmReceivedBlock } from "./_components/confirm-received";
import { CourierDeliveryBlock } from "./_components/courier-delivery";
import { isDeliveryFinished } from "./_components/delivery-finished";
import { DeliveryPinBlock } from "./_components/delivery-pin";
import {
  buildDispatchStatusUpdates,
  DispatchTimeline,
  extractDispatchFromEvents,
  type DispatchOrderEvent,
} from "./_components/dispatch-timeline";
import { DoorPaymentBlock } from "./_components/door-payment";
import { OrderPostDeliveryActions } from "./_components/order-post-delivery-actions";
import { ReportProblemBlock } from "./_components/report-problem";
import { ReviewPromptBlock } from "./_components/review-prompt";

import type { Metadata } from "next";

import { codTrustLine } from "@/lib/cod-trust";

export async function generateMetadata({
  params,
}: {
  params: Promise<{ locale: string }>;
}): Promise<Metadata> {
  const { locale } = await params;
  return buildPageMetadata(locale, "orders", "detail.title", {
    index: false,
    follow: false,
  });
}

type PageProps = {
  params: Promise<{ locale: string; id: string }>;
};

export function generateStaticParams() {
  return LOCALES.map((locale) => ({
    locale,
    id: "00000000-0000-0000-0000-000000000000",
  }));
}

export default async function AccountOrderDetailPage({ params }: PageProps) {
  const { locale, id } = await params;

  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }

  setRequestLocale(locale);
  const { accountId, accessToken } = await getAccountListSession(locale);
  const baseMessages = await getMessages();
  const ordersMessages = await loadNamespace(locale as Locale, "orders");
  const messages = {
    ...baseMessages,
    orders: ordersMessages,
  } as AbstractIntlMessages;
  const t = createTranslator({ locale, messages, namespace: "orders" }) as {
    (key: string, values?: Record<string, string | number>): string;
    /** Unformatted message, for templates the client fills in itself. */
    raw(key: string): unknown;
  };

  const commonT = createTranslator({ locale, messages, namespace: "common" });

  const api = createOrdersApiClient(() => accessToken);

  let order: OrderDetail;
  try {
    order = await api.getOrder(id);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) {
      notFound();
    }
    throw error;
  }

  const isCod = order.payment_mode === "cod";

  const timelineLabels = {
    title: t("timeline.title"),
    steps: {
      placed: t("timeline.placed"),
      paymentHeld: t("timeline.paymentHeld"),
      paymentCod: t("timeline.paymentCod"),
      confirmed: t("timeline.confirmed"),
      processing: t("timeline.processing"),
      ready: readyStageCopy(order.fulfilment, t("timeline.ready"), t("timeline.readyForRider")),
      shipped: t("timeline.shipped"),
      delivered: t("timeline.delivered"),
      // COD: no money is held or released by the platform, so don't say "released".
      completed:
        order.payment_mode === "cod" ? t("timeline.completedCod") : t("timeline.completed"),
      cancelled: t("timeline.cancelled"),
      refunded: t("timeline.refunded"),
    },
    escrow: {
      held: t("escrow.held"),
      // COD: the platform never held the money, so there is nothing "released".
      released: order.payment_mode === "cod" ? "" : t("escrow.released"),
      refunded: t("escrow.refunded"),
      cod: t("escrow.cod"),
      strip: isCod
        ? undefined
        : {
            paid: t("escrow.strip.paid"),
            held: t("escrow.strip.held"),
            released: t("escrow.strip.released"),
          },
    },
    explain: {
      placed: t("timeline.explain.placed"),
      paymentHeld: t("timeline.explain.paymentHeld"),
      paymentCod: t("timeline.explain.paymentCod"),
      confirmed: t("timeline.explain.confirmed"),
      processing: t("timeline.explain.processing"),
      ready: readyStageCopy(
        order.fulfilment,
        t("timeline.explain.ready"),
        t("timeline.explain.readyForRider"),
      ),
      shipped: t("timeline.explain.shipped"),
      delivered: t("timeline.explain.delivered"),
      completed: t("timeline.explain.completed"),
      cancelled: t("timeline.explain.cancelled"),
      refunded: t("timeline.explain.refunded"),
    },
    paymentPending: {
      label: t("list.paymentPending"),
      explain: t("list.paymentPendingHint"),
    },
    now: t("timeline.now"),
  };
  const beforeDispatch = ["placed", "confirmed", "processing", "ready"].includes(order.status);

  // Courier dispatch v1 — owner-only endpoint; a failure here must never break
  // the order page, so it degrades to the legacy dispatch timeline.
  let courierDelivery: CourierDelivery | null = null;
  if (order.fulfilment === "delivery") {
    try {
      courierDelivery = (await api.getDelivery(order.id)).dispatch;
    } catch {
      courierDelivery = null;
    }
  }

  // Delivery PIN (flag delivery_pin). The API alone decides whether this order has one to
  // give (none when a Convergeo courier carries it). Only "has one" is kept here, so the PIN
  // never becomes part of the page; the buyer taps to see it.
  let hasDeliveryPin = false;
  let pinNeedsReview = false;
  if (order.status === "shipped" && order.fulfilment === "delivery") {
    try {
      const deliveryPin = await api.getDeliveryPin(order.id);
      pinNeedsReview = !deliveryPin.pin && deliveryPin.needs_review === true;
      hasDeliveryPin = Boolean(deliveryPin.pin) || pinNeedsReview;
    } catch {
      hasDeliveryPin = false;
    }
  }

  // Pay at the door (flag pay_at_door) — COD delivery only; failures degrade to
  // the existing cash wording.
  let doorPayment: DoorPayment | null = null;
  // A finished delivery has nothing left to pay or hand over (#1601).
  const deliveryFinished = isDeliveryFinished(order.status, courierDelivery?.status);
  if (courierDelivery && order.payment_mode === "cod" && !deliveryFinished) {
    try {
      const door = await api.getDoorPayment(order.id);
      doorPayment = door.enabled ? door : null;
    } catch {
      doorPayment = null;
    }
  }

  const otherOrders = order.related_orders.filter(
    (related: OrderSummary) => related.id !== order.id,
  );

  const dispatchEvents =
    (order as OrderDetail & { dispatch_events?: DispatchOrderEvent[] }).dispatch_events ?? [];
  const dispatchDetails = extractDispatchFromEvents(dispatchEvents);

  const colMainWrap =
    "contents lg:col-start-1 lg:row-start-2 lg:flex lg:min-w-0 lg:flex-col lg:gap-6";
  const colAsideWrap =
    "contents lg:col-start-2 lg:row-start-2 lg:flex lg:min-w-0 lg:flex-col lg:gap-6";

  const content = (
    <section className="flex flex-col gap-4 sm:gap-6 lg:grid lg:grid-cols-[2fr_1fr] lg:items-start lg:gap-6">
      <LiveOrderRefresh status={order.status} />
      <header className="space-y-2 lg:col-span-2 min-w-0">
        <Link
          href={`/${locale}/account/orders`}
          className="inline-flex min-h-11 items-center text-sm font-medium text-primary"
        >
          {t("detail.back")}
        </Link>
        <h2 className="font-display text-h2 text-display-ink">
          {t("detail.orderId", { id: order.id.slice(0, 8).toUpperCase() })}
        </h2>
        <p className="text-sm text-text-2">{t("detail.vendor", { vendor: order.vendor_name })}</p>
        <p className="text-sm text-text-2">
          {order.fulfilment === "pickup"
            ? t("detail.fulfilmentPickup")
            : t("detail.fulfilmentDelivery")}
          {" · "}
          {order.payment_mode === "cod"
            ? t("list.paymentCod")
            : order.paid
              ? t("list.paymentPrepaid")
              : t("list.paymentPending")}
        </p>
        {(order.discount_ngwee ?? 0) > 0 ? (
          <OrderYouSavedLine
            text={t("detail.youSaved", {
              amount: formatK(order.discount_ngwee ?? 0),
            })}
            testId="order-detail-you-saved"
          />
        ) : null}
      </header>

      {/* Main and side columns stack independently on desktop so a tall timeline
          no longer pushes the side cards down. Below lg the wrappers use
          display:contents and order-* keeps the original phone reading order. */}
      <div className={colMainWrap}>
        {isCod ? (
          <div className="min-w-0 order-1">
            <CodTrustLine text={codTrustLine(locale, messages)} testId="order-cod-trust" />
          </div>
        ) : null}

        {hasDeliveryPin ? (
          <div className="min-w-0 order-1">
            <DeliveryPinBlock
              needsReview={pinNeedsReview}
              orderId={order.id}
              labels={{
                title: t("deliveryPin.title"),
                body: t("deliveryPin.body"),
                someoneElse: t("deliveryPin.someoneElse"),
                keepSafe: t("deliveryPin.keepSafe"),
                show: t("deliveryPin.show"),
                loading: t("deliveryPin.loading"),
                hide: t("deliveryPin.hide"),
                gone: t("deliveryPin.gone"),
                needsReview: t("deliveryPin.needsReview"),
                error: t("deliveryPin.error"),
                pinAria: String(t.raw("deliveryPin.pinAria")),
              }}
            />
          </div>
        ) : null}

        <div className="min-w-0 order-2">
          <OrderTimeline
            timeline={order.timeline}
            labels={timelineLabels}
            locale={locale}
            paymentMode={order.payment_mode}
            paid={order.paid}
          />
        </div>

        {courierDelivery ? (
          <div className="min-w-0 order-4">
            <CourierDeliveryBlock
              // Paid by mobile money at the door: no cash is owed, so the cash line must go.
              delivery={
                doorPayment?.settled_via === "mobile_money"
                  ? { ...courierDelivery, cod_amount_ngwee: 0 }
                  : courierDelivery
              }
              locale={locale}
              labels={{
                title: t("courier.title"),
                courier: t("courier.courier"),
                reference: t("courier.reference"),
                statuses: {
                  requested: t("courier.statuses.requested"),
                  accepted: t("courier.statuses.accepted"),
                  picked_up: t("courier.statuses.picked_up"),
                  delivered: t("courier.statuses.delivered"),
                  failed: t("courier.statuses.failed"),
                  cancelled: t("courier.statuses.cancelled"),
                },
                // Cash is always the stated way to pay; mobile money is an extra
                // option offered by the door-payment block when the flag is on.
                codDue: (amount) => t("courier.codDue", { amount }),
                handoverTitle: t("courier.handoverTitle"),
                handoverBody: t("courier.handoverBody"),
                handoverAria: (code) => t("courier.handoverAria", { code }),
                failedBody: t("courier.failedBody"),
              }}
            />
          </div>
        ) : null}

        {doorPayment ? (
          <div className="min-w-0 order-5">
            <DoorPaymentBlock
              orderId={order.id}
              accessToken={accessToken}
              initial={doorPayment}
              labels={{
                title: t("doorPay.title"),
                intro: t.raw("doorPay.intro") as string,
                waitingRider: t("doorPay.waitingRider"),
                payNow: t("doorPay.payNow"),
                sending: t("doorPay.sending"),
                otherNumber: t("doorPay.otherNumber"),
                phoneLabel: t("doorPay.phoneLabel"),
                phoneHelp: t("doorPay.phoneHelp"),
                pending: t("doorPay.pending"),
                checkStatus: t("doorPay.checkStatus"),
                checking: t("doorPay.checking"),
                failed: t("doorPay.failed"),
                attemptsLeftOne: t.raw("doorPay.attemptsLeftOne") as string,
                attemptsLeftOther: t.raw("doorPay.attemptsLeftOther") as string,
                noAttemptsLeft: t("doorPay.noAttemptsLeft"),
                paid: t("doorPay.paid"),
                cash: t.raw("doorPay.cash") as string,
                apiErrors: apiErrorMessages((key) => commonT(key as never)),
                errors: {
                  invalidPhone: t("doorPay.errors.invalidPhone"),
                  operatorUnsupported: t("doorPay.errors.operatorUnsupported"),
                  inFlight: t("doorPay.errors.inFlight"),
                  generic: t("doorPay.errors.generic"),
                },
              }}
            />
          </div>
        ) : null}

        {courierDelivery ? null : (
          <div className="min-w-0 order-6">
            <DispatchTimeline
              locale={locale}
              fulfilment={order.fulfilment}
              status={order.status}
              courier={dispatchDetails.courier}
              trackingNote={dispatchDetails.trackingNote}
              statusUpdates={buildDispatchStatusUpdates(
                order.timeline,
                {
                  processing: t("timeline.processing"),
                  shipped: t("timeline.shipped"),
                  delivered: t("timeline.delivered"),
                },
                dispatchEvents,
              )}
              labels={{
                title: t("dispatch.title"),
                courier: t("dispatch.courier"),
                tracking: t("dispatch.tracking"),
                empty: t("dispatch.empty"),
                statusUpdates: t("dispatch.statusUpdates"),
              }}
            />
          </div>
        )}

        {order.pickup ? (
          <div className="min-w-0 order-7">
            <PickupCredentialsBlock
              orderId={order.id}
              pickup={order.pickup}
              labels={{
                title: t("pickup.title"),
                qrLabel: t("pickup.qrLabel"),
                pinLabel: t("pickup.pinLabel"),
                stubBody: t("pickup.stubBody"),
                pinAria: String(t.raw("pickup.pinAria")),
                qrRefreshing: t("pickup.qrRefreshing"),
                sentToRecipient: t("gift.pinSentToRecipient"),
              }}
            />
          </div>
        ) : null}

        {order.is_gift ? (
          <section className="space-y-2 rounded border border-border bg-surface p-4 lg:p-5 min-w-0 order-9">
            <h3 className="font-display text-h3 text-display-ink">{t("gift.title")}</h3>
            <p className="text-sm text-text-2">{t("gift.body")}</p>
            <Link
              href={`/${locale}/account/orders/${order.id}/gift-receipt`}
              className="inline-flex min-h-11 items-center text-sm font-medium text-primary underline"
            >
              {t("gift.receiptLink")}
            </Link>
          </section>
        ) : null}

        <div className="min-w-0 order-10">
          <InvoiceLinkBlock
            invoice={order.invoice}
            orderId={order.id}
            accessToken={accessToken}
            labels={{
              title: t("invoice.title"),
              download: t("invoice.download"),
              stubHelp: t("invoice.stubHelp"),
              unavailable: t("invoice.unavailable"),
              error: t("invoice.error"),
            }}
          />
        </div>

        <div className="min-w-0 order-12">
          <ConfirmReceivedBlock
            orderId={order.id}
            accessToken={accessToken}
            status={order.status}
            labels={{
              title: t("confirm.title"),
              // COD never touches escrow: no "held/released" wording on cash orders.
              body: isCod ? t("confirm.bodyCod") : t("confirm.body"),
              trust: isCod ? codTrustLine(locale, messages) : t("confirm.trust"),
              button: t("confirm.button"),
              confirming: t("confirm.confirming"),
              done: t("confirm.done"),
              doneBody: isCod ? t("confirm.doneBodyCod") : t("confirm.doneBody"),
              error: t("confirm.error"),
            }}
          />
        </div>

        <div className="min-w-0 order-13">
          <ReportProblemBlock
            orderId={order.id}
            accessToken={accessToken}
            status={order.status}
            labels={{
              title: t("report.title"),
              body: t("report.body"),
              categoryLabel: t("report.categoryLabel"),
              categoryFaulty: t("report.categoryFaulty"),
              categoryWrong: t("report.categoryWrong"),
              categoryNotDelivered: t("report.categoryNotDelivered"),
              categoryOther: t("report.categoryOther"),
              descriptionLabel: t("report.descriptionLabel"),
              descriptionPlaceholder: t("report.descriptionPlaceholder"),
              evidenceLabel: t("report.evidenceLabel"),
              evidenceHelp: t("report.evidenceHelp"),
              addEvidence: t("report.addEvidence"),
              uploading: t("report.uploading"),
              submit: t("report.submit"),
              submitting: t("report.submitting"),
              successLane1: t("report.successLane1"),
              successDispute: t("report.successDispute"),
              successSupport: t("report.successSupport"),
              successGuidance: t("report.successGuidance"),
              error: t("report.error"),
              requiredDescription: t("report.requiredDescription"),
            }}
          />
        </div>

        <div className="min-w-0 order-14">
          <ReviewPromptBlock
            orderId={order.id}
            accessToken={accessToken}
            status={order.status}
            labels={{
              title: t("reviewPrompt.title"),
              body: t("reviewPrompt.body"),
              itemLabel: t("reviewPrompt.itemLabel"),
              ratingLabel: t("reviewPrompt.ratingLabel"),
              starsAria: String(t.raw("reviewPrompt.starsAria")),
              bodyLabel: t("reviewPrompt.bodyLabel"),
              bodyPlaceholder: t("reviewPrompt.bodyPlaceholder"),
              submit: t("reviewPrompt.submit"),
              submitting: t("reviewPrompt.submitting"),
              success: t("reviewPrompt.success"),
              error: t("reviewPrompt.error"),
              editNotice: t("reviewPrompt.editNotice"),
              loading: t("reviewPrompt.loading"),
              starFilled: t("reviewPrompt.starFilled"),
              starEmpty: t("reviewPrompt.starEmpty"),
            }}
          />
        </div>

        <div className="min-w-0 order-15">
          <OrderPostDeliveryActions
            locale={locale}
            orderId={order.id}
            status={order.status}
            labels={{
              actionsTitle: t("detail.actionsTitle"),
              requestReturn: t("detail.requestReturn"),
              openDispute: t("detail.openDispute"),
            }}
          />
        </div>
      </div>

      <div className={colAsideWrap}>
        <section
          aria-labelledby="order-help-heading"
          className="space-y-2 rounded border border-border bg-bg-2 p-4 lg:p-5 min-w-0 order-3"
          data-testid="order-help"
        >
          <h3 id="order-help-heading" className="text-sm font-semibold text-display-ink">
            {t("help.title")}
          </h3>
          <p className="text-sm text-text-2">
            {beforeDispatch ? t("help.beforeDispatch") : t("help.afterDispatch")}
          </p>
          <Link
            href={`/${locale}/contact`}
            className="inline-flex min-h-11 items-center text-sm font-medium text-primary underline-offset-2 hover:underline"
          >
            {t("help.contactCta")}
          </Link>
        </section>

        <section className="space-y-2 rounded border border-border bg-surface p-4 lg:p-5 min-w-0 order-8">
          <h3 className="font-display text-h3 text-display-ink">{t("detail.title")}</h3>
          <ul className="divide-y divide-border">
            {order.items.map((item: OrderItem) => (
              <li key={item.id} className="flex items-center justify-between gap-3 py-3 text-sm">
                <span className="text-display-ink">
                  {t("detail.lineQty", {
                    title: item.title ?? t("detail.untitledItem"),
                    qty: item.qty,
                  })}
                  {item.variant_options && item.variant_options.length > 0 ? (
                    <span
                      className="block text-xs text-text-2"
                      data-testid={`order-line-variant-${item.id}`}
                    >
                      {item.variant_options
                        .map((option) =>
                          t("detail.variantOption", {
                            group: option.group,
                            value: option.value,
                          }),
                        )
                        .join(t("detail.variantSeparator"))}
                    </span>
                  ) : null}
                </span>
                <span className="shrink-0 font-mono text-display-ink">
                  {formatK(item.qty * item.unit_price_ngwee)}
                </span>
              </li>
            ))}
          </ul>
          <dl className="space-y-1 border-t border-border pt-3 text-sm">
            <div className="flex justify-between gap-3">
              <dt className="text-text-2">{t("detail.subtotal")}</dt>
              <dd className="font-mono text-display-ink">{formatK(order.subtotal_ngwee)}</dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-text-2">{t("detail.deliveryFee")}</dt>
              <dd className="font-mono text-display-ink">{formatK(order.delivery_fee_ngwee)}</dd>
            </div>
            {order.discount_ngwee && order.discount_ngwee > 0 ? (
              <div className="flex justify-between gap-3 text-success">
                <dt>{t("detail.discount")}</dt>
                <dd className="font-mono">−{formatK(order.discount_ngwee)}</dd>
              </div>
            ) : null}
            <div className="flex justify-between gap-3 font-medium">
              <dt className="text-display-ink">{t("detail.total")}</dt>
              <dd className="font-mono text-display-ink">{formatK(order.total_ngwee)}</dd>
            </div>
          </dl>
        </section>

        <div className="min-w-0 order-11">
          <BuyAgain
            orderId={order.id}
            accessToken={accessToken}
            locale={locale}
            status={order.status}
            labels={buildBuyAgainLabels(t)}
          />
        </div>
      </div>

      {otherOrders.length > 0 ? (
        <section className="space-y-3 lg:col-span-2 min-w-0 order-20 lg:row-start-3">
          <h3 className="font-display text-h3 text-display-ink">{t("detail.relatedTitle")}</h3>
          <ul className="space-y-2">
            {otherOrders.map((related: OrderSummary) => (
              <li key={related.id}>
                <Link
                  href={`/${locale}/account/orders/${related.id}`}
                  className="flex min-h-11 items-center justify-between rounded border border-border bg-surface px-4 py-3 text-sm"
                >
                  <span>{related.vendor_name}</span>
                  <span className="font-mono">{formatK(related.total_ngwee)}</span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </section>
  );
  return <AccountListBoundary accountId={accountId}>{content}</AccountListBoundary>;
}
