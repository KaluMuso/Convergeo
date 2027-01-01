import { apiErrorMessages } from "@vergeo/config";
import { loadNamespace, LOCALES, type Locale } from "@vergeo/i18n";
import { createTranslator, type AbstractIntlMessages } from "next-intl";
import { getMessages, setRequestLocale } from "next-intl/server";

import { buildPageMetadata } from "../../../../lib/page-title";
import { readLeadTimePhrases } from "../_components/sale-quantity";

import { CheckoutEmptyCart } from "./_components/checkout-empty-cart";
import { CheckoutGuestGate } from "./_components/checkout-guest-gate";
import { CheckoutShellLazy } from "./_components/checkout-shell-lazy";
import { ExistingCheckoutStatus } from "./_components/existing-checkout-status-lazy";
import { GroupCheckoutLazy } from "./_components/group-checkout-lazy";
import { LazyTicketCheckout } from "./_components/lazy-ticket-checkout";
import { resolveGroupParam } from "./_lib/group-checkout";
import { isProductCartEmpty, readProductCartSnapshot } from "./_lib/server-product-cart";

import type { CheckoutExtrasLabels } from "./_components/checkout-extras";
import type { GroupCheckoutLabels } from "./_components/group-checkout";
import type { CheckoutShellLabels } from "./_components/step-fulfilment";
import type { Metadata } from "next";

import { codTrustLine } from "@/lib/cod-trust";

// Message-object nodes read with t.raw (objects, not leaf keys for the i18n sweep).
const COUPON_LABELS_KEY = "checkout.coupon";
const GIFT_LABELS_KEY = "checkout.gift";

export async function generateMetadata({
  params,
}: {
  params: Promise<{ locale: string }>;
}): Promise<Metadata> {
  const { locale } = await params;
  return buildPageMetadata(locale, "checkout", "checkout.pageTitle", {
    index: false,
    follow: false,
  });
}

function buildGroupLabels(
  locale: string,
  messages: AbstractIntlMessages,
  shell: CheckoutShellLabels,
): GroupCheckoutLabels {
  const t = createTranslator({ locale, messages, namespace: "checkout" });
  return {
    pageTitle: t("checkout.group.pageTitle"),
    loading: t("checkout.group.loading"),
    error: t("checkout.group.error"),
    loginRequired: t("checkout.group.loginRequired"),
    forbidden: t("checkout.group.forbidden"),
    notFound: t("checkout.group.notFound"),
    expired: t("checkout.group.expired"),
    notPayable: t("checkout.group.notPayable"),
    ticketHeading: t("checkout.group.ticketHeading"),
    serviceHeading: t("checkout.group.serviceHeading"),
    providerLabel: t("checkout.group.providerLabel"),
    tierLineTemplate: t.raw("checkout.group.tierLine") as string,
    subtotal: t("checkout.group.subtotal"),
    platformFee: t("checkout.group.platformFee"),
    total: t("checkout.group.total"),
    serviceNote: t("checkout.group.serviceNote"),
    payCtaTemplate: t.raw("checkout.group.payCta") as string,
    viewOrder: t("checkout.group.viewOrder"),
    escrowTitle: shell.review.escrowTitle,
    escrowSteps: [shell.review.escrowStep1, shell.review.escrowStep2, shell.review.escrowStep3],
    payment: shell.payment,
  };
}

type PageProps = {
  params: Promise<{ locale: string }>;
  searchParams?: Promise<Record<string, string | string[] | undefined>>;
};

export function generateStaticParams() {
  return LOCALES.map((locale) => ({ locale }));
}

function buildCheckoutLabels(locale: string, messages: AbstractIntlMessages): CheckoutShellLabels {
  const t = createTranslator({ locale, messages, namespace: "checkout" });
  // Shared plain-language API error sentences live in the always-loaded `common` namespace.
  const commonT = createTranslator({ locale, messages, namespace: "common" });

  return {
    pageTitle: t("checkout.pageTitle"),
    stepAnnouncementTemplate: String(t.raw("checkout.stepAnnouncement")),
    doneIndicator: t("checkout.doneIndicator"),
    steps: {
      contact: t("checkout.steps.contact"),
      fulfilment: t("checkout.steps.fulfilment"),
      payment: t("checkout.steps.payment"),
      review: t("checkout.steps.review"),
    },
    contact: {
      guestGate: {
        title: t("guestGate.title"),
        body: t("guestGate.body"),
        signIn: t("guestGate.signIn"),
        createAccount: t("guestGate.createAccount"),
      },
      codesOff: t("checkout.contact.codesOff"),
      codeIfAccount: t("checkout.contact.codeIfAccount"),
      title: t("checkout.contact.title"),
      subtitle: t("checkout.contact.subtitle"),
      phoneLabel: t("checkout.contact.phoneLabel"),
      phoneHelp: t("checkout.contact.phoneHelp"),
      phonePlaceholder: t("checkout.contact.phonePlaceholder"),
      countryCode: t("checkout.contact.countryCode"),
      nationalNumber: t("checkout.contact.nationalNumber"),
      sendOtp: t("checkout.contact.sendOtp"),
      verifyOtp: t("checkout.contact.verifyOtp"),
      otpAria: t("checkout.contact.otpAria"),
      otpDigitTemplate: String(t.raw("checkout.contact.otpDigit")),
      resend: t("checkout.contact.resend"),
      sayHiHint: String(t.raw("checkout.contact.sayHiHint")).replace(
        "{resend}",
        t("checkout.contact.resend"),
      ),
      sayHiLink: t("checkout.contact.sayHiLink"),
      otherSignIn: t("checkout.contact.otherSignIn"),
      resendInTemplate: String(t.raw("checkout.contact.resendIn")),
      changePhone: t("checkout.contact.changePhone"),
      loading: t("checkout.contact.loading"),
      required: t("checkout.contact.required"),
      invalidPhone: t("checkout.contact.invalidPhone"),
      sendFailed: t("checkout.contact.sendFailed"),
      codeLimit: t("checkout.contact.codeLimit"),
      wrongCode: t("checkout.contact.wrongCode"),
      expired: t("checkout.contact.expired"),
      throttledTemplate: String(t.raw("checkout.contact.throttled")),
      generic: t("checkout.contact.generic"),
      skippedLoggedIn: t("checkout.contact.skippedLoggedIn"),
      needPhone: t("checkout.contact.needPhone"),
      savePhone: t("checkout.contact.savePhone"),
      saveFailed: t("checkout.contact.saveFailed"),
      phoneTaken: t("checkout.contact.phoneTaken"),
      phoneMismatch: t("checkout.contact.phoneMismatch"),
      needContactPhone: t("checkout.contact.needContactPhone"),
      contactOnlyNote: t("checkout.contact.contactOnlyNote"),
      saveContactPhone: t("checkout.contact.saveContactPhone"),
      whatsappOptIn: t("checkout.contact.whatsappOptIn"),
      whatsappStopHint: t("checkout.contact.whatsappStopHint"),
    },
    fulfilment: {
      title: t("checkout.fulfilment.title"),
      subtitle: t("checkout.fulfilment.subtitle"),
      delivery: t("checkout.fulfilment.delivery"),
      pickup: t("checkout.fulfilment.pickup"),
      landmarkLabel: t("checkout.fulfilment.landmarkLabel"),
      landmarkPlaceholder: t("checkout.fulfilment.landmarkPlaceholder"),
      landmarkHelp: t("checkout.fulfilment.landmarkHelp"),
      addressLabel: t("checkout.fulfilment.addressLabel"),
      zoneFeeTemplate: String(t.raw("checkout.fulfilment.zoneFee")),
      zoneFree: t("checkout.fulfilment.zoneFree"),
      zoneLabelTemplate: String(t.raw("checkout.fulfilment.zoneLabel")),
      pickupAtTemplate: String(t.raw("checkout.fulfilment.pickupAt")),
      pickupHoursTemplate: String(t.raw("checkout.fulfilment.pickupHours")),
      pickupClosed: t("checkout.fulfilment.pickupClosed"),
      outsideZone: t("checkout.fulfilment.outsideZone"),
      notOffered: t("checkout.fulfilment.notOffered"),
      pickupUnavailable: t("checkout.fulfilment.pickupUnavailable"),
      mixedHint: t("checkout.fulfilment.mixedHint"),
      continue: t("checkout.fulfilment.continue"),
      subtotal: t("checkout.fulfilment.subtotal"),
      deliveryFees: t("checkout.fulfilment.deliveryFees"),
      deliveryFeesPending: t("checkout.fulfilment.deliveryFeesPending"),
      total: t("checkout.fulfilment.total"),
      loading: t("checkout.contact.loading"),
      error: t("checkout.error"),
      guide: {
        deliveryHelp: t("checkout.fulfilment.guide.deliveryHelp"),
        pickupHelp: t("checkout.fulfilment.guide.pickupHelp"),
        groupHint: t("checkout.fulfilment.guide.groupHint"),
        tipsTitle: t("checkout.fulfilment.guide.tipsTitle"),
        tip1: t("checkout.fulfilment.guide.tip1"),
        tip2: t("checkout.fulfilment.guide.tip2"),
        tip3: t("checkout.fulfilment.guide.tip3"),
        landmarkRequired: t("checkout.fulfilment.guide.landmarkRequired"),
        cutoffTitle: t("checkout.fulfilment.guide.cutoffTitle"),
        cutoffBefore: t("checkout.fulfilment.guide.cutoffBefore"),
        cutoffAfter: t("checkout.fulfilment.guide.cutoffAfter"),
        cutoffClosed: t("checkout.fulfilment.guide.cutoffClosed"),
        shopConfirmsDay: t("checkout.fulfilment.guide.shopConfirmsDay"),
        cutoffMadeToOrder: t("checkout.fulfilment.guide.cutoffMadeToOrder"),
        promiseTodayTemplate: String(t.raw("checkout.fulfilment.guide.promiseToday")),
        promiseTomorrowTemplate: String(t.raw("checkout.fulfilment.guide.promiseTomorrow")),
        promiseLaterTemplate: String(t.raw("checkout.fulfilment.guide.promiseLater")),
      },
      area: {
        label: t("checkout.fulfilment.area.label"),
        help: t("checkout.fulfilment.area.help"),
        searchPlaceholder: t("checkout.fulfilment.area.searchPlaceholder"),
        noMatch: t("checkout.fulfilment.area.noMatch"),
        notListed: t("checkout.fulfilment.area.notListed"),
        change: t("checkout.fulfilment.area.change"),
        selectedTemplate: String(t.raw("checkout.fulfilment.area.selected")),
        unavailable: t("checkout.fulfilment.area.unavailable"),
        typeLabel: t("checkout.fulfilment.area.typeLabel"),
        home: t("checkout.fulfilment.area.home"),
        work: t("checkout.fulfilment.area.work"),
        workHelp: t("checkout.fulfilment.area.workHelp"),
      },
    },
    payment: {
      title: t("checkout.payment.title"),
      subtitle: t("checkout.payment.subtitle"),
      momo: t("checkout.payment.momo"),
      card: t("checkout.payment.card"),
      cod: t("checkout.payment.cod"),
      momoHelp: t("checkout.payment.momoHelp"),
      cardHelp: t("checkout.payment.cardHelp"),
      codHelp: t("checkout.payment.codHelp"),
      railMtn: t("checkout.payment.railMtn"),
      railAirtel: t("checkout.payment.railAirtel"),
      payerLabel: t("checkout.payment.payerLabel"),
      payerHelp: t("checkout.payment.payerHelp"),
      payerPlaceholder: t("checkout.payment.payerPlaceholder"),
      countryCode: t("checkout.payment.countryCode"),
      nationalNumber: t("checkout.payment.nationalNumber"),
      cardExplainer: t("checkout.payment.cardExplainer"),
      escrowExplainer: t("checkout.payment.escrowExplainer"),
      providerFeeNote: t("checkout.payment.providerFeeNote"),
      codIneligibleTemplate: String(t.raw("checkout.payment.codIneligible")),
      codUnavailableTitle: t("checkout.payment.codUnavailableTitle"),
      codNeedsVerifiedPhone: t("checkout.payment.codNeedsVerifiedPhone"),
      codSwitchedOff: t("checkout.payment.codSwitchedOff"),
      codNotForTickets: t("checkout.payment.codNotForTickets"),
      codNotForThisOrder: t("checkout.payment.codNotForThisOrder"),
      selected: t("checkout.payment.selected"),
      unavailable: t("checkout.payment.unavailable"),
      continue: t("checkout.payment.continue"),
      loading: t("checkout.payment.loading"),
      required: t("checkout.payment.required"),
      invalidPayer: t("checkout.payment.invalidPayer"),
      railRequired: t("checkout.payment.railRequired"),
      codRejected: t("checkout.payment.codRejected"),
      codOpenOrderLimit: t("checkout.payment.codOpenOrderLimit"),
      railRejected: t("checkout.payment.railRejected"),
      railMismatch: t("checkout.payment.railMismatch"),
      railZamtel: t("checkout.payment.railZamtel"),
      error: t("checkout.payment.error"),
      paymentsDisabled: t("checkout.payment.paymentsDisabled"),
      apiErrors: apiErrorMessages((key) => commonT(key as never)),
      codGuide: {
        title: t("checkout.payment.codGuide.title"),
        step1: t("checkout.payment.codGuide.step1"),
        step2: t.raw("checkout.payment.codGuide.step2") as string,
        step3: t("checkout.payment.codGuide.step3"),
        capNote: t.raw("checkout.payment.codGuide.capNote") as string,
        overCap: t.raw("checkout.payment.codGuide.overCap") as string,
        editCart: t("checkout.payment.codGuide.editCart"),
      },
      pilotOrderLimit: String(t.raw("checkout.payment.pilotOrderLimit")),
      pilotDailyLimit: String(t.raw("checkout.payment.pilotDailyLimit")),
      pilotPlatformLimit: t("checkout.payment.pilotPlatformLimit"),
    },
    review: {
      title: t("checkout.review.title"),
      subtitle: t("checkout.review.subtitle"),
      typeProducts: t("checkout.review.typeProducts"),
      typeEventTickets: t("checkout.review.typeEventTickets"),
      ticketLine: String(t.raw("checkout.review.ticketLine")),
      platformFee: t("checkout.review.platformFee"),
      lineItems: t("checkout.review.lineItems"),
      untitledItem: t("cart.untitledItem"),
      qtyTemplate: String(t.raw("checkout.review.qty")),
      variantOption: String(t.raw("variant.option")),
      variantSeparator: String(t.raw("variant.separator")),
      saleUnits: {
        each: t("cart.saleUnits.each"),
        metre: t("cart.saleUnits.metre"),
        kg: t("cart.saleUnits.kg"),
        litre: t("cart.saleUnits.litre"),
        bag: t("cart.saleUnits.bag"),
        sqm: t("cart.saleUnits.sqm"),
      },
      madeToOrderLeadTime: String(t.raw("cart.madeToOrderLeadTime")),
      leadTimeWhen: readLeadTimePhrases((form) => String(t.raw(`cart.leadTimeWhen.${form}`))),
      estimatedReady: String(t.raw("checkout.review.estimatedReady")),
      estimatedDelivery: String(t.raw("checkout.review.estimatedDelivery")),
      shopConfirmsDay: t("checkout.review.shopConfirmsDay"),
      subtotal: t("checkout.review.subtotal"),
      deliveryFees: t("checkout.review.deliveryFees"),
      total: t("checkout.review.total"),
      paymentMethod: t("checkout.review.paymentMethod"),
      methodMomoTemplate: String(t.raw("checkout.review.methodMomo")),
      methodCard: t("checkout.review.methodCard"),
      methodCod: t("checkout.review.methodCod"),
      railMtn: t("checkout.review.railMtn"),
      railAirtel: t("checkout.review.railAirtel"),
      payerNumberTemplate: String(t.raw("checkout.review.payerNumber")),
      escrowTitle: t("checkout.review.escrowTitle"),
      escrowStep1: t("checkout.review.escrowStep1"),
      escrowStep2: t("checkout.review.escrowStep2"),
      escrowStep3: t("checkout.review.escrowStep3"),
      consentLabel: t("checkout.review.consentLabel"),
      consentRequired: t("checkout.review.consentRequired"),
      deliveryConsent: {
        label: t("checkout.review.deliveryConsent.label"),
        hint: t("checkout.review.deliveryConsent.hint"),
        saveFailed: t("checkout.review.deliveryConsent.saveFailed"),
      },
      placeOrder: t("checkout.review.placeOrder"),
      loading: t("checkout.review.loading"),
      placingOrder: t("checkout.review.placingOrder"),
      placeOrderUnavailable: t("checkout.review.placeOrderUnavailable"),
      whatHappensNext: t("checkout.review.whatHappensNext"),
      nextMomo: t("checkout.review.nextMomo"),
      nextCard: t("checkout.review.nextCard"),
      nextCod: t("checkout.review.nextCod"),
      codGuide: {
        title: t("checkout.review.codGuide.title"),
        step1: t("checkout.review.codGuide.step1"),
        step2: t("checkout.review.codGuide.step2"),
        step3: t.raw("checkout.review.codGuide.step3") as string,
        deliveryTo: t.raw("checkout.review.codGuide.deliveryTo") as string,
        deliveryNoLandmark: t("checkout.review.codGuide.deliveryNoLandmark"),
        pickupFromSeller: t("checkout.review.codGuide.pickupFromSeller"),
        placeOrderCod: t("checkout.review.codGuide.placeOrderCod"),
        trustLine: codTrustLine(locale, messages),
      },
      discount: t.raw("checkout.review.discount") as string,
    },
    extras: {
      coupon: t.raw(COUPON_LABELS_KEY) as CheckoutExtrasLabels["coupon"],
      gift: t.raw(GIFT_LABELS_KEY) as CheckoutExtrasLabels["gift"],
    },
    countdown: {
      label: t("checkout.countdown.label"),
      expired: t("checkout.countdown.expired"),
      ariaLiveTemplate: String(t.raw("checkout.countdown.ariaLive")),
    },
    reservationExpired: t("checkout.reservationExpired"),
    loading: t("checkout.loading"),
    error: t("checkout.error"),
    emptyCart: t("checkout.emptyCart"),
    continueShopping: t("cart.browseCta"),
    returnsCta: t("cart.emptyReturnsCta"),
    retry: t("checkout.retry"),
    backToCart: t("checkout.backToCart"),
    overCodCapTemplate: t.raw("checkout.overCodCap") as string,
  };
}

export default async function CheckoutPage({ params, searchParams }: PageProps) {
  const { locale } = await params;

  if (!LOCALES.includes(locale as Locale)) {
    return null;
  }

  setRequestLocale(locale);
  const baseMessages = await getMessages();
  const checkoutMessages = await loadNamespace(locale as Locale, "checkout");
  const messages = {
    ...baseMessages,
    checkout: checkoutMessages,
  } as AbstractIntlMessages;
  const query = (await searchParams) ?? {};
  const hasSession = Object.prototype.hasOwnProperty.call(query, "session");
  const hasGroup = Object.prototype.hasOwnProperty.call(query, "group");

  // #760 service-deposit group checkout: the job accept flow hands off with
  // ?group=<id>&kind=service_deposit.
  // It pays the deposit obligation's group; tickets keep the ticket checkout below.
  // Legacy ?session=…&kind=service_deposit links keep the read-only status view below.
  if (query.kind === "service_deposit" && !hasSession) {
    const depositGroupId = resolveGroupParam(query);
    if (
      typeof depositGroupId === "string" &&
      /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(depositGroupId)
    ) {
      const labels = buildCheckoutLabels(locale, messages);
      return (
        <div className="lg:mx-auto lg:w-full lg:max-w-2xl">
          <GroupCheckoutLazy
            locale={locale}
            groupId={depositGroupId}
            labels={buildGroupLabels(locale, messages, labels)}
          />
        </div>
      );
    }
  }

  // Ticket purchases (and their card retries) hand off with a valid ?group=;
  // the ticket checkout owns that payment. Service-deposit handoffs use
  // ?session=, and any invalid or ambiguous handoff fails closed below.
  if (
    hasGroup &&
    !hasSession &&
    typeof query.group === "string" &&
    /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(query.group)
  ) {
    const labels = buildCheckoutLabels(locale, messages);
    const checkoutT = createTranslator({
      locale,
      messages,
      namespace: "checkout",
    });
    const ticketMessages = await loadNamespace(locale as Locale, "events");
    const ticketT = createTranslator({
      locale,
      messages: { events: ticketMessages } as AbstractIntlMessages,
      namespace: "events",
    });
    return (
      <div className="lg:mx-auto lg:w-full lg:max-w-2xl">
        <LazyTicketCheckout
          locale={locale}
          groupId={query.group}
          retry={query.retry === "1"}
          labels={labels}
          loginLabel={ticketT("ticketPurchase.loginRequired")}
          payLabel={ticketT("ticketPurchase.payCta")}
          retryLabel={checkoutT("checkout.pending.retry")}
          cancelledLabel={checkoutT("checkout.pending.cancelledTitle")}
          expiredLabel={checkoutT("checkout.pending.timeoutTitle")}
          ordersLabel={checkoutT("checkout.pending.viewOrder")}
        />
      </div>
    );
  }

  // Supplied handoffs never fall through to product-cart creation, even invalid ones.
  if (hasSession || hasGroup) {
    const suppliedId = hasSession ? query.session : query.group;
    const groupId =
      hasSession !== hasGroup &&
      typeof suppliedId === "string" &&
      /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(suppliedId)
        ? suppliedId
        : null;
    const t = createTranslator({ locale, messages, namespace: "checkout" });
    const ordersMessages = await loadNamespace(locale as Locale, "orders");
    const orders = createTranslator({
      locale,
      messages: { orders: ordersMessages } as AbstractIntlMessages,
      namespace: "orders",
    });
    const adminMessages = await loadNamespace(locale as Locale, "admin");
    const admin = createTranslator({
      locale,
      messages: { admin: adminMessages } as AbstractIntlMessages,
      namespace: "admin",
    });

    return (
      <div className="lg:mx-auto lg:w-full lg:max-w-2xl">
        <ExistingCheckoutStatus
          key={`${locale}:${groupId ?? "invalid"}`}
          groupId={groupId}
          labels={{
            title: t("checkout.pageTitle"),
            loading: t("checkout.contact.loading"),
            error: t("checkout.error"),
            expired: t("checkout.countdown.expired"),
            statusTemplate: orders.raw("list.status"),
            // These existing labels are neutral states, not payment outcomes.
            pending: admin("business.queue.filter.pending"),
            completed: orders("status.completed"),
            payment: t("checkout.steps.payment"),
            unavailable: t("checkout.payment.unavailable"),
          }}
        />
      </div>
    );
  }
  const snapshot = await readProductCartSnapshot();
  if (snapshot && isProductCartEmpty(snapshot)) {
    const t = createTranslator({ locale, messages, namespace: "checkout" });
    const empty = (
      <CheckoutEmptyCart
        locale={locale}
        emptyCart={t("checkout.emptyCart")}
        continueShopping={t("cart.browseCta")}
        returnsCta={t("cart.emptyReturnsCta")}
      />
    );
    return (
      <div className="lg:mx-auto lg:w-full lg:max-w-2xl">
        {snapshot.signedIn ? (
          empty
        ) : (
          // The guest cart cookie belongs to the API host, so only the browser can read it.
          <CheckoutGuestGate
            locale={locale}
            title={t("guestGate.title")}
            body={t("guestGate.body")}
            signIn={t("guestGate.signIn")}
            createAccount={t("guestGate.createAccount")}
            loading={t("cart.loading")}
            browse={t("cart.browseCta")}
            empty={empty}
            checkout={
              <CheckoutShellLazy locale={locale} labels={buildCheckoutLabels(locale, messages)} />
            }
          />
        )}
      </div>
    );
  }

  const labels = buildCheckoutLabels(locale, messages);

  return (
    <div className="max-w-full overflow-x-clip lg:mx-auto lg:w-full lg:max-w-2xl">
      <CheckoutShellLazy locale={locale} labels={labels} />
    </div>
  );
}
