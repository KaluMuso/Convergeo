"use client";

import { useEffect, useRef } from "react";

import { SERVICE_SIDEBAR_CTA_ID } from "./service-booking-mode";
import { ServiceStickyCta, type ServiceStickyCtaProps } from "./service-sticky-cta";

export function ServicePageSticky(props: Omit<ServiceStickyCtaProps, "observeRef">) {
  const observeRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    observeRef.current = document.getElementById(SERVICE_SIDEBAR_CTA_ID);
  }, []);

  return <ServiceStickyCta {...props} observeRef={observeRef} />;
}
