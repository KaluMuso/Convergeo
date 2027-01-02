import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import vendor from "../../../../../packages/i18n/messages/en/vendor.json";

import { PartnerADemoChrome } from "./_components/partner-a-demo-chrome";
import { PartnerReceiveView } from "./_components/partner-receive-view";
import { PartnerReportView } from "./_components/partner-report-view";
import { PartnerADemoProvider, usePartnerADemo } from "./_lib/partner-a-demo-context";

vi.mock("next/navigation", () => ({
  usePathname: () => window.location.pathname,
}));
vi.mock("next/dynamic", () => ({
  default:
    () =>
    ({ onCameraDenied }: { onCameraDenied: () => void }) => (
      <button onClick={onCameraDenied}>deny</button>
    ),
}));

function ParcelProblems() {
  const { parcels } = usePartnerADemo();
  return <div data-testid="problems">{parcels.filter((p) => p.problem).map((p) => p.number)}</div>;
}

function renderDemo(children: React.ReactNode) {
  return render(
    <NextIntlClientProvider locale="en" messages={{ vendor }} timeZone="UTC">
      <PartnerADemoProvider>{children}</PartnerADemoProvider>
    </NextIntlClientProvider>,
  );
}

describe("Partner demo", () => {
  afterEach(() => {
    cleanup();
    window.history.replaceState(null, "", "/");
  });

  it("uses the theme's primary foreground and background together on the current tab", () => {
    window.history.replaceState(null, "", "/en/partner");
    renderDemo(<PartnerADemoChrome locale="en">{null}</PartnerADemoChrome>);
    const tab = screen.getByRole("link", { current: "page" });
    expect(tab.classList.contains("bg-primary")).toBe(true);
    expect(tab.classList.contains("text-[color:var(--primary-btn-fg)]")).toBe(true);
  });

  it("keeps the banner, title and scrollable tabs inside the shared mobile gutters", () => {
    const { container } = renderDemo(<PartnerADemoChrome locale="en">{null}</PartnerADemoChrome>);
    const wrapper = container.querySelector(".ds-container");
    const tabs = screen.getByRole("navigation");
    expect(wrapper?.contains(screen.getByText(vendor.partnerA.demoBanner))).toBe(true);
    expect(wrapper?.contains(screen.getByText(vendor.partnerA.title))).toBe(true);
    expect(wrapper?.contains(tabs)).toBe(true);
    expect(tabs.classList.contains("overflow-x-auto")).toBe(true);
    expect(tabs.className).not.toContain("-mx-");
  });

  it("carries sample state through the document navigation to Receive", () => {
    window.history.replaceState(null, "", "/en/partner/report");
    const view = renderDemo(
      <PartnerADemoChrome locale="en">
        <PartnerReportView />
      </PartnerADemoChrome>,
    );
    fireEvent.change(screen.getByRole("combobox"), {
      target: { value: "coppervale" },
    });
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "PA-DEMO-101" },
    });
    fireEvent.click(screen.getByRole("button"));
    const receive = screen.getByRole("link", {
      name: vendor.partnerA.nav.receive,
    });
    receive.addEventListener("click", (event) => event.preventDefault());
    fireEvent.click(receive);
    view.unmount();
    window.history.replaceState(null, "", "/en/partner/receive");
    renderDemo(
      <PartnerADemoChrome locale="en">
        <ParcelProblems />
      </PartnerADemoChrome>,
    );
    expect((screen.getByRole("combobox") as HTMLSelectElement).value).toBe("coppervale");
    expect(screen.getByTestId("problems").textContent).toBe("PA-DEMO-101");
  });

  it("accepts a typed sample number after camera refusal", () => {
    renderDemo(<PartnerReceiveView />);
    fireEvent.click(screen.getByText("deny"));
    expect(screen.getByText(vendor.partnerA.receive.cameraDenied)).toBeTruthy();
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "pa-demo-101" },
    });
    fireEvent.click(screen.getByTestId("partner-receive-submit"));
    expect(screen.getByRole("status").textContent).toBe(vendor.partnerA.receive.resultOk);
  });

  it("rejects unknown numbers without saving and accepts a corrected sample number", () => {
    renderDemo(
      <>
        <PartnerReportView />
        <ParcelProblems />
      </>,
    );
    const input = screen.getByRole("textbox");
    const submit = screen.getByRole("button");
    fireEvent.change(input, { target: { value: "PA-DEMO-999" } });
    fireEvent.click(submit);
    expect(screen.getByRole("alert").textContent).toBe(vendor.partnerA.report.notFound);
    expect(screen.queryByText(vendor.partnerA.report.saved)).toBeNull();
    expect(screen.getByTestId("problems").textContent).toBe("");
    fireEvent.change(input, { target: { value: " pa-demo-101 " } });
    expect(screen.queryByRole("alert")).toBeNull();
    fireEvent.click(submit);
    expect(screen.getByRole("status").textContent).toBe(vendor.partnerA.report.saved);
    expect(screen.getByTestId("problems").textContent).toBe("PA-DEMO-101");
  });
});
