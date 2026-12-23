// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import socialMessages from "../../../../../../../packages/i18n/messages/en/social.json";

import { AddPeoplePanel } from "./add-people-panel";
import { ChatPanel } from "./chat-panel";
import { ContactsList } from "./contacts-list";
import { RequestsPanel } from "./requests-panel";

const supportsContactPicker = vi.fn(() => false);

const contactsApiMock = vi.hoisted(() => ({
  getPhoneDiscovery: vi.fn().mockResolvedValue({ enabled: false, pepper_configured: true }),
  getQr: vi.fn().mockResolvedValue({ handle: "demo", payload: "vgo:add:demo" }),
  sendRequest: vi.fn(),
  discoverHashes: vi.fn().mockResolvedValue({ items: [] }),
  setPhoneDiscovery: vi.fn(),
  listContacts: vi.fn(),
  listRequests: vi.fn(),
  listMessages: vi.fn(),
  sendMessage: vi.fn(),
  acceptRequest: vi.fn(),
  ignoreRequest: vi.fn(),
  blockUser: vi.fn(),
}));

vi.mock("../../../../../lib/social/phone", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../../../../lib/social/phone")>();
  return {
    ...actual,
    supportsContactPicker: (...args: Parameters<typeof actual.supportsContactPicker>) =>
      supportsContactPicker(...args),
  };
});

vi.mock("../../../../../lib/social/contacts-api", () => ({
  contactsApi: contactsApiMock,
}));

function wrap(ui: Parameters<typeof NextIntlClientProvider>[0]["children"]) {
  return (
    <NextIntlClientProvider locale="en" messages={{ social: socialMessages }}>
      {ui}
    </NextIntlClientProvider>
  );
}

describe("AddPeoplePanel", () => {
  afterEach(() => {
    cleanup();
    supportsContactPicker.mockReset();
    supportsContactPicker.mockReturnValue(false);
    vi.clearAllMocks();
  });

  it("shows Contact Picker button only when supported", () => {
    supportsContactPicker.mockReturnValue(true);
    render(wrap(<AddPeoplePanel locale="en" siteOrigin="https://www.vergeo5.com" />));
    expect(screen.getByTestId("contact-picker-button")).toBeInTheDocument();
    expect(screen.queryByTestId("share-fallback")).not.toBeInTheDocument();
  });

  it("shows share fallback with wa.me when Contact Picker is unsupported", () => {
    supportsContactPicker.mockReturnValue(false);
    render(wrap(<AddPeoplePanel locale="en" siteOrigin="https://www.vergeo5.com" />));
    expect(screen.getByTestId("share-fallback")).toBeInTheDocument();
    expect(screen.queryByTestId("contact-picker-button")).not.toBeInTheDocument();
    const invite = screen.getByRole("link", { name: socialMessages.add.inviteWhatsApp });
    expect(invite.getAttribute("href")).toMatch(/^https:\/\/wa\.me\/\?text=/);
  });

  it("announces feedback when a handle request is sent", async () => {
    contactsApiMock.sendRequest.mockResolvedValue(undefined);
    const user = userEvent.setup();
    render(wrap(<AddPeoplePanel locale="en" siteOrigin="https://www.vergeo5.com" />));
    await user.type(screen.getByLabelText(socialMessages.add.handleLabel), "kalu_shop");
    await user.click(screen.getByRole("button", { name: socialMessages.add.sendRequest }));
    await waitFor(() =>
      expect(screen.getByRole("status")).toHaveTextContent(socialMessages.add.feedback.sent),
    );
  });
});

describe("ChatPanel", () => {
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("shows loading then messages", async () => {
    contactsApiMock.listMessages.mockResolvedValue({
      items: [{ id: "m1", body: "Hello", created_at: "2026-01-01T12:00:00Z" }],
    });
    render(wrap(<ChatPanel threadId="thread-1" />));
    expect(screen.getByText(socialMessages.chat.loading)).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("Hello")).toBeInTheDocument());
    expect(screen.getByLabelText(socialMessages.chat.messageLabel)).toBeInTheDocument();
  });

  it("shows empty state when there are no messages", async () => {
    contactsApiMock.listMessages.mockResolvedValue({ items: [] });
    render(wrap(<ChatPanel threadId="thread-1" />));
    await waitFor(() => expect(screen.getByText(socialMessages.chat.empty)).toBeInTheDocument());
  });
});

describe("ContactsList", () => {
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("renders contacts with 44px action links", async () => {
    contactsApiMock.listContacts.mockResolvedValue({
      items: [
        {
          user_id: "u1",
          display_name: "Ama",
          handle: "ama",
          thread_id: "thread-9",
        },
      ],
    });
    render(wrap(<ContactsList locale="en" />));
    await waitFor(() => expect(screen.getByTestId("contacts-list")).toBeInTheDocument());
    const message = screen.getByRole("link", { name: socialMessages.contacts.message });
    expect(message).toHaveAttribute("href", "/en/account/people/chats/thread-9");
    expect(message.className).toMatch(/min-h-11/);
  });

  it("shows error state separately from empty", async () => {
    contactsApiMock.listContacts.mockRejectedValue(new Error("network"));
    render(wrap(<ContactsList locale="en" />));
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(socialMessages.contacts.error),
    );
  });
});

describe("RequestsPanel", () => {
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("lists incoming requests with touch-sized actions", async () => {
    contactsApiMock.listRequests.mockImplementation((dir: string) => {
      if (dir === "in") {
        return Promise.resolve({
          items: [
            {
              id: "r1",
              note: "Friend request",
              status: "pending",
              from_user: "u2",
              outgoing: false,
            },
          ],
        });
      }
      return Promise.resolve({ items: [] });
    });
    render(wrap(<RequestsPanel />));
    await waitFor(() => expect(screen.getByTestId("requests-panel")).toBeInTheDocument());
    expect(screen.getByText("Friend request")).toBeInTheDocument();
    const accept = screen.getByRole("button", { name: socialMessages.requests.accept });
    expect(accept.className).toMatch(/min-h-11/);
  });
});
