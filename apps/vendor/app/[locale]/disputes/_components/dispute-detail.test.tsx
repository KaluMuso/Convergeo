import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

const request = vi.fn();

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({ session: { access_token: "token" }, loading: false }),
}));
vi.mock("@vergeo/config", () => ({ createApiClient: () => ({ request }) }));
vi.mock("next-intl", () => ({
  useTranslations: (ns?: string) => (key: string) => (ns ? `${ns}.${key}` : key),
}));
vi.mock("next/link", () => ({
  default: ({ href, children }: { href: string; children: React.ReactNode }) => (
    <a href={href}>{children}</a>
  ),
}));

import { VendorDisputeDetailView } from "./dispute-detail";

afterEach(() => {
  cleanup();
  request.mockReset();
});

describe("VendorDisputeDetailView (P7 / V089)", () => {
  it("asks for a written response before sending an empty answer", async () => {
    request.mockResolvedValue({
      id: "dsp-1",
      order_id: "ord-1",
      status: "open",
      evidence_paths: [],
      vendor_response: null,
    });
    const user = userEvent.setup();
    render(<VendorDisputeDetailView disputeId="dsp-1" />);
    await screen.findByLabelText("vendor.disputes.detail.responseLabel");
    await user.click(screen.getByRole("button", { name: "vendor.disputes.detail.submit" }));
    expect(screen.getByText("vendor.disputes.detail.responseRequired")).toBeTruthy();
    expect(request).toHaveBeenCalledTimes(1);
  });

  it("shows loading then detail for an open dispute", async () => {
    request.mockResolvedValue({
      id: "dsp-1",
      order_id: "ord-1",
      status: "open",
      evidence_paths: [],
      vendor_response: null,
    });
    render(<VendorDisputeDetailView disputeId="dsp-1" />);
    expect(screen.getByTestId("dispute-detail-loading")).toBeTruthy();
    expect(await screen.findByLabelText("vendor.disputes.detail.responseLabel")).toBeTruthy();
    expect(screen.getByRole("button", { name: "vendor.disputes.detail.addEvidence" })).toBeTruthy();
  });

  it("shows what the buyer wrote, from the opening row only", async () => {
    request.mockResolvedValue({
      id: "dsp-1",
      order_id: "ord-1",
      status: "open",
      evidence_paths: [],
      vendor_response: null,
      timeline: [
        { from_status: null, to_status: "open", note: "The phone arrived cracked" },
        { from_status: "open", to_status: "open", note: "Staff note: refund approved" },
      ],
    });
    render(<VendorDisputeDetailView disputeId="dsp-1" />);
    expect((await screen.findByTestId("dispute-buyer-complaint")).textContent).toContain(
      "The phone arrived cracked",
    );
    expect(screen.queryByText(/Staff note/)).toBeNull();
  });

  it("shows no complaint box when the opening row has no note", async () => {
    request.mockResolvedValue({
      id: "dsp-1",
      order_id: "ord-1",
      status: "open",
      evidence_paths: [],
      vendor_response: null,
      timeline: [{ from_status: "open", note: "Staff only" }],
    });
    render(<VendorDisputeDetailView disputeId="dsp-1" />);
    await screen.findByTestId("dispute-detail-title").catch(() => null);
    await waitFor(() => expect(screen.queryByTestId("dispute-detail-loading")).toBeNull());
    expect(screen.queryByTestId("dispute-buyer-complaint")).toBeNull();
    expect(screen.queryByText(/Staff only/)).toBeNull();
  });

  it("never shows a staff note that has no from_status as the buyer's words", async () => {
    request.mockResolvedValue({
      id: "dsp-1",
      order_id: "ord-1",
      status: "open",
      evidence_paths: [],
      vendor_response: null,
      timeline: [{ from_status: null, to_status: "None", note: "STAFF ONLY text" }],
    });
    render(<VendorDisputeDetailView disputeId="dsp-1" />);
    await waitFor(() => expect(screen.queryByTestId("dispute-detail-loading")).toBeNull());
    expect(screen.queryByTestId("dispute-buyer-complaint")).toBeNull();
    expect(screen.queryByText(/STAFF ONLY/)).toBeNull();
  });

  it("shows error state with retry when loading fails", async () => {
    const user = userEvent.setup();
    request.mockRejectedValueOnce(new Error("network"));
    request.mockResolvedValueOnce({
      id: "dsp-1",
      order_id: "ord-1",
      status: "open",
      evidence_paths: [],
      vendor_response: null,
    });
    render(<VendorDisputeDetailView disputeId="dsp-1" />);
    expect(await screen.findByTestId("dispute-detail-error-state")).toBeTruthy();
    await user.click(screen.getByTestId("dispute-detail-error-state-retry"));
    await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
  });
});
