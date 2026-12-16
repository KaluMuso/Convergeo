// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { WhatsappOptInField } from "./whatsapp-opt-in-field";

afterEach(cleanup);

describe("WhatsappOptInField", () => {
  it("starts unchecked and links label to the input", async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(
      <WhatsappOptInField
        id="wa-opt"
        label="Send me WhatsApp updates"
        stopHint="Reply STOP to opt out."
        checked={false}
        onChange={onChange}
      />,
    );

    const box = screen.getByTestId("whatsapp-opt-in") as HTMLInputElement;
    expect(box.checked).toBe(false);
    expect(screen.getByText("Reply STOP to opt out.")).toBeInTheDocument();

    await user.click(screen.getByLabelText("Send me WhatsApp updates"));
    expect(onChange).toHaveBeenCalledWith(true);
  });
});
