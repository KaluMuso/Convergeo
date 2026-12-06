// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const request = vi.fn();
vi.mock("@vergeo/config", () => ({ createApiClient: () => ({ request }) }));
vi.mock("../../../../../lib/customer-session", () => ({
  useSession: () => ({ session: { access_token: "t" }, loading: false }),
}));
vi.mock("../../../../../lib/api-base-url", () => ({ resolveApiBaseUrl: () => "http://api" }));

import { PickupCredentialsBlock, QR_STALE_AFTER_MS } from "./pickup-credentials";

const labels = {
  title: "Collecting",
  qrLabel: "Show this code",
  pinLabel: "PIN",
  stubBody: "stub",
  pinAria: "PIN {pin}",
  qrRefreshing: "Refreshing your code",
};
const pickup = { qr_token: "r1.abc".repeat(10), pin: "123456", stub: false, qr_rotate_seconds: 60 };

beforeEach(() => {
  vi.useFakeTimers();
  request.mockReset();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("PickupCredentialsBlock rotation", () => {
  it("hides the QR (keeps the PIN) once refreshes keep failing past the stale window", async () => {
    request.mockRejectedValue(new Error("offline"));
    render(<PickupCredentialsBlock orderId="o1" pickup={pickup} labels={labels} />);
    expect(screen.getByRole("img", { name: labels.qrLabel })).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(QR_STALE_AFTER_MS + 6000);
    });
    expect(screen.queryByRole("img", { name: labels.qrLabel })).toBeNull();
    expect(screen.getByText("Refreshing your code")).toBeInTheDocument();
    expect(screen.getByLabelText("PIN 123456")).toBeInTheDocument();
  });

  it("keeps showing the QR while refreshes succeed", async () => {
    request.mockResolvedValue({ ...pickup, qr_token: "r1.fresh".repeat(8) });
    render(<PickupCredentialsBlock orderId="o1" pickup={pickup} labels={labels} />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(QR_STALE_AFTER_MS + 6000);
    });
    expect(screen.getByRole("img", { name: labels.qrLabel })).toBeInTheDocument();
  });
});
