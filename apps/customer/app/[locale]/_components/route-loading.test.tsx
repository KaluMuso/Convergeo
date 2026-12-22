// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it } from "vitest";

import BetaLoading from "../(marketing)/beta/loading";
import BookAVisitLoading from "../(marketing)/book-a-visit/loading";
import HelpArticleLoading from "../(marketing)/help/[slug]/loading";
import HelpLoading from "../(marketing)/help/loading";
import PrivacyLoading from "../(marketing)/legal/privacy/loading";
import ReturnsLoading from "../(marketing)/legal/returns/loading";
import BrowseLoading from "../(shop)/browse/loading";
import CalendarLoading from "../(shop)/calendar/loading";
import enCommon from "../../../../../packages/i18n/messages/en/common.json";
import ClipLoading from "../clips/[id]/loading";
import ClipsLoading from "../clips/loading";

import type { ComponentType } from "react";

const loaders: [string, ComponentType][] = [
  ["beta", BetaLoading],
  ["book-a-visit", BookAVisitLoading],
  ["help", HelpLoading],
  ["help article", HelpArticleLoading],
  ["privacy", PrivacyLoading],
  ["returns", ReturnsLoading],
  ["browse", BrowseLoading],
  ["calendar", CalendarLoading],
  ["clips", ClipsLoading],
  ["clip detail", ClipLoading],
];

afterEach(cleanup);

describe("route loading states", () => {
  // The layout provider only carries `common`, so any other namespace must not be needed.
  it.each(loaders)("%s announces loading with only the common messages", (_name, Loading) => {
    render(
      <NextIntlClientProvider
        locale="en"
        messages={{ common: enCommon }}
        onError={(error) => {
          throw error;
        }}
      >
        <Loading />
      </NextIntlClientProvider>,
    );
    expect(screen.getByText(enCommon.common.loading)).toBeTruthy();
  });
});
