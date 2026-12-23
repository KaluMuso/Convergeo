import React from "react";
import { describe, expect, it, vi } from "vitest";

import account from "../../../../../../packages/i18n/messages/en/account.json";

const listAddresses = vi.fn().mockResolvedValue([]);

vi.mock("../_components/account-api", () => ({
  createAccountApiClient: () => ({ listAddresses }),
}));

vi.mock("../_components/account-server", () => ({
  getAccountAccessToken: vi.fn().mockResolvedValue("token"),
  getAccountTranslator: vi.fn().mockImplementation(async () => {
    const { createTranslator } = await import("next-intl");
    return createTranslator({
      locale: "en",
      messages: { account },
      namespace: "account",
    });
  }),
}));

vi.mock("../_components/address-manager", () => ({
  AddressManager: ({ labels }: { labels: { emptyTitle: string } }) => (
    <div data-testid="address-manager">{labels.emptyTitle}</div>
  ),
}));

vi.mock("next-intl/server", () => ({
  setRequestLocale: vi.fn(),
  getRequestConfig: (config: unknown) => config,
}));

import AccountAddressesPage from "./page";

function collectText(node: unknown, out: string[] = []): string[] {
  if (typeof node === "string") out.push(node);
  else if (Array.isArray(node)) node.forEach((child) => collectText(child, out));
  else if (node && typeof node === "object" && "props" in node) {
    collectText((node as { props: { children?: unknown } }).props.children, out);
  }
  return out;
}

describe("account addresses page", () => {
  it("renders the translated heading and fetches addresses", async () => {
    const tree = await AccountAddressesPage({ params: Promise.resolve({ locale: "en" }) });
    const text = collectText(tree).join(" ");
    expect(text).toContain(account.addresses.title);
    expect(listAddresses).toHaveBeenCalled();
  });
});
