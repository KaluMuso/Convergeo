// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import customerClipsMessages from "../../../../../../packages/i18n/messages/en/customerClips.json";

import { ReportClipDialog } from "./report-clip-dialog";

const report = vi.fn();

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({
    session: { access_token: "token" },
    loading: false,
  }),
}));

vi.mock("../../../../lib/customer-clips/client", () => ({
  createCustomerClipsClient: () => ({
    report,
  }),
}));

function wrap(ui: React.ReactNode) {
  return (
    <NextIntlClientProvider
      locale="en"
      messages={{ customerClips: customerClipsMessages }}
      onError={() => {}}
    >
      {ui}
    </NextIntlClientProvider>
  );
}

describe("ReportClipDialog", () => {
  beforeEach(() => {
    report.mockReset();
  });

  it("submits a report", async () => {
    const user = userEvent.setup();
    report.mockResolvedValue({ report_id: "r1" });
    render(wrap(<ReportClipDialog clipId="clip-1" open onClose={vi.fn()} />));
    await user.click(screen.getByTestId("customer-clip-report-submit"));
    await waitFor(() => {
      expect(screen.getByTestId("customer-clip-report-done")).toBeInTheDocument();
    });
    expect(report).toHaveBeenCalledWith("clip-1", expect.objectContaining({ reason: "spam" }));
  });

  it("shows duplicate message", async () => {
    const user = userEvent.setup();
    report.mockRejectedValue({ code: "duplicate_report" });
    render(wrap(<ReportClipDialog clipId="clip-1" open onClose={vi.fn()} />));
    await user.click(screen.getByTestId("customer-clip-report-submit"));
    await waitFor(() => {
      expect(screen.getByTestId("customer-clip-report-duplicate")).toBeInTheDocument();
    });
  });
});
