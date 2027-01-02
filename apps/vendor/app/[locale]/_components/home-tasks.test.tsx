import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { expect, it } from "vitest";

import vendor from "../../../../../packages/i18n/messages/en/vendor.json";

import { HomeTaskList } from "./home-tasks";

it("renders one locale link per task and distinguishes empty from unavailable", () => {
  const view = (empty = false, incomplete = false) => (
    <NextIntlClientProvider messages={{ vendor }} locale="en" timeZone="Africa/Lusaka">
      <HomeTaskList
        locale="en"
        incomplete={incomplete}
        tasks={
          empty
            ? []
            : [
                { key: "ordersWaitingUrgent", count: 44, tone: "danger", href: "/orders" },
                { key: "returns", tone: "warning", href: "/returns" },
                { key: "licences", tone: "warning", href: "/onboarding/licences" },
                { key: "questions", tone: "info", href: "/questions" },
                { key: "lowStock", tone: "warning", href: "/listings" },
              ]
        }
      />
    </NextIntlClientProvider>
  );
  const { rerender } = render(view());
  expect(screen.getAllByRole("link").map((link) => link.getAttribute("href"))).toEqual([
    "/en/orders",
    "/en/returns",
    "/en/onboarding/licences",
    "/en/questions",
    "/en/listings",
  ]);
  rerender(view(true));
  expect(screen.getByText(vendor.home.tasks.progressComplete)).toBeTruthy();
  rerender(view(true, true));
  expect(screen.getByText(vendor.home.tasks.incomplete)).toBeTruthy();
});
