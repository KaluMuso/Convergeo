"use client";

import { ApiError, createApiClient } from "@vergeo/config";
import { LinkButton } from "@vergeo/ui/src/link-button";
import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { resolveApiBaseUrl } from "../../../../../../lib/api-base-url";
import { useSession } from "../../../../../../lib/customer-session";
import { groupRoutesFromQuery } from "../../_lib/group-checkout";
import { resolveCardVerifyViewState } from "../../_lib/payment-outcome";

type WidgetCustomer = {
  email: string;
  first_name: string;
  last_name: string;
  phone: string;
};

type CardSession = {
  payment_id: string;
  checkout_group_id: string;
  reference: string;
  amount_major: string;
  currency: string;
  amount_ngwee: number;
  widget_script_url: string;
  customer: WidgetCustomer;
  service_job_id?: string | null;
  /** Who bears Lenco's collection fee (API config; "customer" by default). */
  bearer?: "customer" | "merchant";
};

type VerifyResult = {
  payment_id: string;
  checkout_group_id: string;
  status: string;
  verified: boolean;
  order_confirmed: boolean;
  held?: boolean;
  retry_checkout?: boolean;
  order_kept?: boolean;
};

type LencoPaidResult = {
  reference: string;
};

type LencoPayConfig = {
  key: string;
  email: string;
  reference: string;
  amount: string;
  currency: string;
  label: string;
  bearer?: "customer" | "merchant";
  channels: Array<"card" | "mobile-money">;
  customer: {
    firstName: string;
    lastName: string;
    phone: string;
  };
  onSuccess: (result: LencoPaidResult) => void;
  onClose: () => void;
};

type LencoPayGlobal = {
  getPaid: (config: LencoPayConfig) => void;
};

declare global {
  interface Window {
    LencoPay?: LencoPayGlobal;
  }
}

type ViewState =
  "loading" | "opening" | "verifying" | "success" | "failed" | "held" | "pending" | "error";

function getApiBaseUrl(): string | null {
  return resolveApiBaseUrl();
}

function getLencoPublicKey(): string | null {
  const key = process.env.NEXT_PUBLIC_LENCO_PUBLIC_KEY;
  return key && key.trim().length > 0 ? key.trim() : null;
}

function loadScript(src: string): Promise<void> {
  return new Promise((resolve, reject) => {
    const existing = document.querySelector(`script[src="${src}"]`);
    if (existing) {
      resolve();
      return;
    }
    const script = document.createElement("script");
    script.src = src;
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => reject(new Error("widget_script_load_failed"));
    document.body.appendChild(script);
  });
}

export default function CardCheckoutPage() {
  const params = useParams<{ locale: string; paymentId: string }>();
  const searchParams = useSearchParams();
  const locale = params.locale;
  const paymentId = params.paymentId;
  // Messages are provided as { checkout: <checkout.json> }, whose card copy lives
  // under checkout.checkout.card.
  const t = useTranslations("checkout.checkout.card");
  const tGroup = useTranslations("checkout.checkout.group");
  const { session, loading: sessionLoading } = useSession();

  const [viewState, setViewState] = useState<ViewState>("loading");
  const [sessionData, setSessionData] = useState<CardSession | null>(null);
  const widgetOpened = useRef(false);

  // Service-deposit card payments from the #760 group checkout carry
  // ?group=&kind=service_deposit(&job=) so retry returns to that group's checkout and
  // success lands on the job thread. Ticket card retries keep the ticket checkout's
  // ?group=&retry=1 hand-back.
  const groupRoutes = useMemo(
    () =>
      groupRoutesFromQuery(locale, searchParams.get("group") ?? "", {
        kind: searchParams.get("kind") ?? undefined,
        job: searchParams.get("job") ?? undefined,
      }),
    [locale, searchParams],
  );
  const groupKind = searchParams.get("kind");
  // A kept order is paid from "To pay". Going back to the cart would let the buyer order twice.
  const [orderKept, setOrderKept] = useState(searchParams.get("kept") === "1");
  const checkoutPaymentPath = useMemo(() => {
    if (orderKept) return `/${locale}/account/orders/to-pay`;
    if (groupRoutes && groupKind === "service_deposit") return groupRoutes.checkout;
    const group = searchParams.get("group");
    return group &&
      /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(group)
      ? `/${locale}/checkout?group=${encodeURIComponent(group)}&retry=1`
      : `/${locale}/checkout`;
  }, [groupKind, groupRoutes, locale, orderKept, searchParams]);
  const ordersPath = useMemo(() => `/${locale}/account/orders`, [locale]);

  const verifyReturn = useCallback(
    async (clientStatus: "success" | "failed" | "closed" | "pending") => {
      if (!session?.access_token) {
        setViewState("error");
        return null;
      }
      const apiBase = getApiBaseUrl();
      if (!apiBase) {
        setViewState("error");
        return null;
      }
      setViewState("verifying");
      const client = createApiClient({
        baseUrl: apiBase,
        getToken: () => session.access_token,
      });
      try {
        return await client.request<VerifyResult>(`/payments/card/${paymentId}/verify`, {
          method: "POST",
          body: JSON.stringify({ client_status: clientStatus }),
        });
      } catch {
        setViewState("error");
        return null;
      }
    },
    [paymentId, session?.access_token],
  );

  const handleVerifyOutcome = useCallback((result: VerifyResult | null) => {
    if (!result) {
      return;
    }
    if (result.order_kept) {
      setOrderKept(true);
    }
    setViewState(resolveCardVerifyViewState(result));
  }, []);

  const openWidget = useCallback(
    async (cardSession: CardSession) => {
      const publicKey = getLencoPublicKey();
      if (!publicKey || !window.LencoPay) {
        setViewState("error");
        return;
      }
      setViewState("opening");
      window.LencoPay.getPaid({
        key: publicKey,
        email: cardSession.customer.email,
        reference: cardSession.reference,
        amount: cardSession.amount_major,
        currency: cardSession.currency,
        label: t("widgetLabel"),
        // Older API responses omit it; the widget then uses its own default.
        ...(cardSession.bearer ? { bearer: cardSession.bearer } : {}),
        channels: ["card"],
        customer: {
          firstName: cardSession.customer.first_name,
          lastName: cardSession.customer.last_name,
          phone: cardSession.customer.phone,
        },
        onSuccess: () => {
          void (async () => {
            const result = await verifyReturn("success");
            handleVerifyOutcome(result);
          })();
        },
        onClose: () => {
          void (async () => {
            const result = await verifyReturn("closed");
            handleVerifyOutcome(result);
          })();
        },
      });
    },
    [handleVerifyOutcome, verifyReturn],
  );

  useEffect(() => {
    if (sessionLoading) {
      return;
    }
    if (!session?.access_token) {
      setViewState("error");
      return;
    }

    const returnStatus = searchParams.get("status");
    if (returnStatus === "success" || returnStatus === "failed") {
      void (async () => {
        const result = await verifyReturn(returnStatus === "success" ? "success" : "failed");
        handleVerifyOutcome(result);
      })();
      return;
    }

    if (widgetOpened.current) {
      return;
    }

    void (async () => {
      const apiBase = getApiBaseUrl();
      if (!apiBase) {
        setViewState("error");
        return;
      }
      const client = createApiClient({
        baseUrl: apiBase,
        getToken: () => session.access_token,
      });
      try {
        const cardSession = await client.request<CardSession>(
          `/payments/card/${paymentId}/session`,
        );
        setSessionData(cardSession);
        const publicKey = getLencoPublicKey();
        if (!publicKey) {
          setViewState("error");
          return;
        }
        await loadScript(cardSession.widget_script_url);
        widgetOpened.current = true;
        await openWidget(cardSession);
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) {
          setViewState("error");
          return;
        }
        setViewState("error");
      }
    })();
  }, [
    handleVerifyOutcome,
    openWidget,
    paymentId,
    searchParams,
    session?.access_token,
    sessionLoading,
    verifyReturn,
  ]);

  // The payment could not be opened or checked, so nothing has said yet if the order is kept.
  useEffect(() => {
    const apiBase = getApiBaseUrl();
    if (viewState !== "error" || orderKept || !session?.access_token || !apiBase) {
      return;
    }
    let active = true;
    const client = createApiClient({ baseUrl: apiBase, getToken: () => session.access_token });
    client
      .request<{ order_kept?: boolean }>(
        `/payments/status?payment=${encodeURIComponent(paymentId)}`,
      )
      .then((status) => {
        if (active && status.order_kept) {
          setOrderKept(true);
        }
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [orderKept, paymentId, session?.access_token, viewState]);

  const statusMessage = (() => {
    switch (viewState) {
      case "loading":
        return t("loading");
      case "opening":
        return t("openingWidget");
      case "verifying":
        return t("verifying");
      case "success":
        return t("successBody");
      case "failed":
        return t("failedBody");
      case "held":
        return t("heldBody");
      case "pending":
        return t("pendingBody");
      default:
        return t("error");
    }
  })();

  const title = (() => {
    switch (viewState) {
      case "success":
        return t("successTitle");
      case "failed":
        return t("failedTitle");
      case "held":
        return t("heldTitle");
      case "pending":
        return t("pendingTitle");
      case "error":
        return t("widgetUnavailable");
      default:
        return t("pageTitle");
    }
  })();

  const successHref =
    groupRoutes && groupKind === "service_deposit"
      ? groupRoutes.success
      : sessionData?.service_job_id
        ? `/${locale}/account/jobs/${sessionData.service_job_id}`
        : ordersPath;

  return (
    <div className="mx-auto flex w-full max-w-md flex-col gap-6 py-8">
      <header className="space-y-2 text-center">
        <h1 className="font-display text-h1 text-display-ink">{title}</h1>
        <p className="font-body text-sm text-text-2">{t("subtitle")}</p>
      </header>

      <section
        className="space-y-4 rounded-card border border-border bg-surface p-5 text-center"
        aria-live="polite"
        data-testid={`payment-card-${viewState}`}
      >
        <p className="font-body text-sm text-text-2">{statusMessage}</p>
        {sessionData ? (
          <p className="font-mono text-sm text-text">
            {sessionData.amount_major} {sessionData.currency}
          </p>
        ) : null}
        <p className="font-body text-xs text-text-3">{t("secureNote")}</p>
      </section>

      {viewState === "success" ? (
        <LinkButton
          href={successHref}
          variant="primary"
          className="w-full px-5 text-sm"
          LinkComponent={Link}
        >
          {successHref.includes("/account/jobs/") ? tGroup("viewJob") : t("viewOrders")}
        </LinkButton>
      ) : null}

      {viewState === "failed" || viewState === "error" ? (
        <LinkButton
          href={checkoutPaymentPath}
          variant="secondary"
          className="w-full px-5 text-sm"
          LinkComponent={Link}
        >
          {t("retryPayment")}
        </LinkButton>
      ) : null}

      {viewState === "pending" ? (
        <button
          type="button"
          className="inline-flex min-h-11 w-full items-center justify-center rounded bg-primary px-5 text-sm font-medium text-surface"
          onClick={() => {
            void (async () => {
              const result = await verifyReturn("pending");
              handleVerifyOutcome(result);
            })();
          }}
        >
          {t("verifying")}
        </button>
      ) : null}
    </div>
  );
}
