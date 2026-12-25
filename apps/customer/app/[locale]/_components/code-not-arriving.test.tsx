// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CodeNotArriving, getWhatsappSayHiLink } from "./code-not-arriving";

const view = <CodeNotArriving hint="Code not arriving?" linkLabel="Say Hi" />;

afterEach(() => {
  cleanup();
  vi.unstubAllEnvs();
});

describe("CodeNotArriving", () => {
  it("links to the sending number, not the support number", () => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "true");
    vi.stubEnv("NEXT_PUBLIC_WHATSAPP_SENDER", "+260 900 000 001");
    vi.stubEnv("NEXT_PUBLIC_SUPPORT_WHATSAPP", "+260 900 000 002");
    render(view);
    expect(screen.getByRole("link", { name: "Say Hi" })).toHaveAttribute(
      "href",
      "https://wa.me/260900000001?text=Hi",
    );
  });

  it.each(["false", ""])("stays hidden while phone sign-in is off (%j)", (flag) => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", flag);
    vi.stubEnv("NEXT_PUBLIC_WHATSAPP_SENDER", "+260900000001");
    expect(getWhatsappSayHiLink()).toBeNull();
    const { container } = render(view);
    expect(container).toBeEmptyDOMElement();
  });

  it("keeps the advice and email or Google, without the link, when the number is unset", () => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "true");
    vi.stubEnv("NEXT_PUBLIC_WHATSAPP_SENDER", "");
    vi.stubEnv("NEXT_PUBLIC_SUPPORT_WHATSAPP", "+260900000002");
    render(
      <CodeNotArriving
        hint="Code not arriving?"
        linkLabel="Say Hi"
        other={{ href: "/en/login", label: "Use email or Google" }}
      />,
    );
    expect(screen.queryByRole("link", { name: "Say Hi" })).not.toBeInTheDocument();
    expect(screen.getByText("Code not arriving?")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Use email or Google" })).toBeInTheDocument();
  });

  it("orders the advice, then Send us Hi, then email or Google", () => {
    vi.stubEnv("NEXT_PUBLIC_PHONE_OTP_ENABLED", "true");
    vi.stubEnv("NEXT_PUBLIC_WHATSAPP_SENDER", "+260900000001");
    render(
      <CodeNotArriving
        hint="Code not arriving?"
        linkLabel="Say Hi"
        other={{ href: "/en/login", label: "Use email or Google" }}
      />,
    );
    expect(screen.getByTestId("code-not-arriving").textContent).toBe(
      "Code not arriving?Say HiUse email or Google",
    );
  });
});
