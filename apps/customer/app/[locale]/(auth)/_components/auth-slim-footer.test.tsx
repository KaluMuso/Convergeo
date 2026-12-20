// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { AuthSlimFooter } from "./auth-slim-footer";

afterEach(cleanup);

const labels = {
  navLabel: "Footer links",
  help: "Help centre",
  privacy: "Privacy policy",
  terms: "Terms of service",
  returns: "Returns & refunds",
  contact: "Contact us",
  whatsapp: "WhatsApp",
};

describe("AuthSlimFooter", () => {
  it("links Terms, Returns, Help, Contact and WhatsApp when configured", () => {
    render(
      <AuthSlimFooter
        locale="en"
        labels={labels}
        whatsappHref="https://wa.me/260000000000"
        localeSwitcher={null}
      />,
    );
    expect(screen.getByRole("link", { name: "Terms of service" })).toHaveAttribute(
      "href",
      "/en/legal/terms",
    );
    expect(screen.getByRole("link", { name: "Returns & refunds" })).toHaveAttribute(
      "href",
      "/en/legal/returns",
    );
    expect(screen.getByRole("link", { name: "Help centre" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Contact us" })).toHaveAttribute("href", "/en/contact");
    expect(screen.getByRole("link", { name: "WhatsApp" })).toHaveAttribute(
      "href",
      "https://wa.me/260000000000",
    );
  });

  it("hides WhatsApp when no support number is configured", () => {
    render(<AuthSlimFooter locale="en" labels={labels} localeSwitcher={null} />);
    expect(screen.queryByRole("link", { name: "WhatsApp" })).not.toBeInTheDocument();
  });
});
