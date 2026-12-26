// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  ENQUIRY_MESSAGE_PAGE,
  ENQUIRY_THREAD_PAGE,
  EnquiryInbox,
  type EnquiryInboxApi,
} from "./enquiry-inbox";

afterEach(cleanup);

const labels = {
  loading: "loading",
  loadFailed: "load failed",
  retry: "retry",
  empty: "empty",
  unknownSubject: "a listing",
  you: "you",
  them: "buyer",
  statusOpen: "needs reply",
  statusAnswered: "answered",
  statusClosed: "closed",
  replyLabel: "your reply",
  send: "send",
  sending: "sending",
  sendFailed: "not sent",
  close: "close",
  closeConfirm: "yes close",
  closeCancel: "keep",
  closing: "closing",
  closeFailed: "not closed",
  closedNote: "no more messages",
  sent: "sent",
  sendRejected: "not allowed",
  tooFast: "too fast",
  older: "older",
};

function fakeApi(overrides: Partial<EnquiryInboxApi> = {}) {
  let status = "open";
  const api: EnquiryInboxApi = {
    listThreads: vi.fn(async () => [
      { id: "t1", status, subject_title: "Sandals", last_message_at: null },
    ]),
    listMessages: vi.fn(async () => [
      { id: "m1", sender_role: "customer", body: "Size 42?", created_at: "2026-12-01T10:00:00Z" },
    ]),
    reply: vi.fn(async () => {
      status = "answered";
    }),
    close: vi.fn(async () => {
      status = "closed";
    }),
    ...overrides,
  };
  return api;
}

function show(api: EnquiryInboxApi) {
  render(<EnquiryInbox api={api} viewer="vendor" labels={labels} formatDate={() => "1 Dec"} />);
}

async function openThread() {
  await userEvent.click(await screen.findByRole("button", { name: /Sandals/ }));
  await screen.findByText("Size 42?");
}

describe("EnquiryInbox", () => {
  it("sends a reply and shows the new status", async () => {
    const api = fakeApi();
    show(api);
    await openThread();
    await userEvent.type(screen.getByLabelText("your reply"), "  Yes  ");
    await userEvent.click(screen.getByRole("button", { name: "send" }));
    await waitFor(() => expect(api.reply).toHaveBeenCalledWith("t1", "Yes"));
    expect(await screen.findByText("answered")).toBeTruthy();
  });

  it("closes only after a second confirmation, then offers no reply box", async () => {
    const api = fakeApi();
    show(api);
    await openThread();
    await userEvent.click(screen.getByRole("button", { name: "close" }));
    expect(api.close).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "yes close" }));
    expect(await screen.findByText("no more messages")).toBeTruthy();
    expect(screen.queryByLabelText("your reply")).toBeNull();
  });

  it("keeps the draft and says so when a reply fails", async () => {
    const api = fakeApi({
      reply: vi.fn(async () => {
        throw new Error("offline");
      }),
    });
    show(api);
    await openThread();
    await userEvent.type(screen.getByLabelText("your reply"), "Yes");
    await userEvent.click(screen.getByRole("button", { name: "send" }));
    expect(await screen.findByText("not sent")).toBeTruthy();
    expect((screen.getByLabelText("your reply") as HTMLTextAreaElement).value).toBe("Yes");
  });

  it("reads past the first page of messages", async () => {
    const page = Array.from({ length: ENQUIRY_MESSAGE_PAGE }, (_, i) => ({
      id: `m${i}`,
      sender_role: "customer",
      body: i === 0 ? "Size 42?" : `m ${i}`,
      created_at: "2026-12-01T10:00:00Z",
    }));
    const last = { ...page[0]!, id: "z", body: "newest" };
    const listMessages = vi.fn(async (_id: string, offset: number) =>
      offset === 0 ? page : [last],
    );
    show(fakeApi({ listMessages }));
    await openThread();
    expect(await screen.findByText("newest")).toBeTruthy();
    expect(listMessages).toHaveBeenLastCalledWith("t1", ENQUIRY_MESSAGE_PAGE);
  });

  it("keeps a draft while the conversation is collapsed", async () => {
    show(fakeApi());
    await openThread();
    await userEvent.type(screen.getByLabelText("your reply"), "half written");
    const row = screen.getByRole("button", { name: /Sandals/ });
    await userEvent.click(row);
    await userEvent.click(row);
    expect((screen.getByLabelText("your reply") as HTMLTextAreaElement).value).toBe("half written");
  });

  it("says why a message was refused", async () => {
    const api = fakeApi({
      reply: vi.fn(async () => {
        throw Object.assign(new Error("x"), { code: "enquiry.prohibited_content" });
      }),
    });
    show(api);
    await openThread();
    await userEvent.type(screen.getByLabelText("your reply"), "Yes");
    await userEvent.click(screen.getByRole("button", { name: "send" }));
    expect(await screen.findByText("not allowed")).toBeTruthy();
  });

  it("loads older conversations on request", async () => {
    const listThreads = vi.fn(async (offset: number) =>
      Array.from({ length: offset === 0 ? ENQUIRY_THREAD_PAGE : 1 }, (_, i) => ({
        id: `t${offset + i}`,
        status: "open",
        subject_title: `Item ${offset + i}`,
        last_message_at: null,
      })),
    );
    show(fakeApi({ listThreads }));
    await userEvent.click(await screen.findByRole("button", { name: "older" }));
    expect(await screen.findByText(`Item ${ENQUIRY_THREAD_PAGE}`)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "older" })).toBeNull();
  });
});
