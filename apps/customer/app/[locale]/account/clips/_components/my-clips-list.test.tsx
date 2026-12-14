// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import customerClipsMessages from "../../../../../../../packages/i18n/messages/en/customerClips.json";

import { MyClipsList } from "./my-clips-list";

const listMine = vi.fn();

vi.mock("@vergeo/auth/use-session", () => ({
  useSession: () => ({
    session: { access_token: "token" },
    loading: false,
  }),
}));

vi.mock("../../../../../lib/customer-clips/client", () => ({
  createCustomerClipsClient: () => ({
    listMine,
  }),
}));

vi.mock("@vergeo/ui/src/empty-state", () => ({
  EmptyState: ({ title, "data-testid": testId }: { title: string; "data-testid"?: string }) => (
    <div data-testid={testId}>{title}</div>
  ),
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

describe("MyClipsList", () => {
  beforeEach(() => {
    listMine.mockReset();
  });

  it("renders empty state", async () => {
    listMine.mockResolvedValue({
      items: [],
      weekly_cap: 2,
      remaining_this_week: 2,
      window_days: 7,
    });
    render(wrap(<MyClipsList locale="en" />));
    await waitFor(() => {
      expect(screen.getByTestId("my-clips-empty")).toBeInTheDocument();
    });
  });

  it("renders error state on failure", async () => {
    listMine.mockRejectedValue(new Error("fail"));
    render(wrap(<MyClipsList locale="en" />));
    await waitFor(() => {
      expect(screen.getByTestId("my-clips-error")).toBeInTheDocument();
    });
  });

  it("shows rejection reason for rejected clips", async () => {
    listMine.mockResolvedValue({
      items: [
        {
          id: "c1",
          status: "rejected",
          caption: null,
          poster_url: null,
          duration_s: 12,
          renditions: {},
          published_at: null,
          rejection_reason: "Guidelines",
          created_at: "2026-01-01",
        },
      ],
      weekly_cap: 2,
      remaining_this_week: 1,
      window_days: 7,
    });
    render(wrap(<MyClipsList locale="en" />));
    await waitFor(() => {
      expect(screen.getByTestId("my-clip-rejection")).toHaveTextContent("Guidelines");
    });
  });
});
