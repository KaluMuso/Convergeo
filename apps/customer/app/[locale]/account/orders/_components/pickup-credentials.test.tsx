// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { PickupCredentialsBlock } from "./pickup-credentials";

afterEach(cleanup);

const labels = {
  title: "Collecting your order",
  qrLabel: "Show this code to the seller",
  pinLabel: "Or tell them this number",
  stubBody: "Not ready yet",
  pinAria: "Pickup PIN: {pin}",
  sentToRecipient: "Sent to recipient",
};

// Same shape the API signs: base64url(order:vendor:nonce:version:hmac), ~220 chars.
const TOKEN =
  "MGIxYzJkM2UtMDAwMC00MDAwLTgwMDAtMDAwMDAwMDAwMDAxOjNmMmEtYjFjMi00ZDVlLTlhOGItMTIzNDU2Nzg5MGFiOkFCQ2RlRmdIaWpLbG1Ob1BxUnN0VXY6MTphYmNkZWYwMTIzNDU2Nzg5YWJjZGVmMDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWYwMTIzNDU2Nzg5";

describe("PickupCredentialsBlock", () => {
  it("renders the pickup QR as a real image (svg with modules), not a text token", () => {
    const { container } = render(
      <PickupCredentialsBlock
        pickup={{ qr_token: TOKEN, pin: "123456", stub: false }}
        labels={labels}
      />,
    );
    const qr = screen.getByRole("img", { name: labels.qrLabel });
    expect(qr.tagName.toLowerCase()).toBe("svg");
    const path = qr.querySelector("path");
    expect(path?.getAttribute("d")?.length ?? 0).toBeGreaterThan(200);
    expect(container.textContent).not.toContain(TOKEN);
    expect(screen.getByLabelText("Pickup PIN: 123456")).toHaveTextContent("123456");
  });

  it("shows no QR or PIN for gift orders (payer never sees credentials)", () => {
    render(
      <PickupCredentialsBlock pickup={{ stub: false, sent_to_recipient: true }} labels={labels} />,
    );
    expect(screen.queryByRole("img")).toBeNull();
    expect(screen.getByText("Sent to recipient")).toBeInTheDocument();
  });
});
