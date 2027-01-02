// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it } from "vitest";

import marketing from "../../../../../../../packages/i18n/messages/en/marketing.json";
import { buildSearchIndex, getAllArticles } from "../_lib/content";

import { HelpSearch } from "./help-search";

const messages = { marketing };
const index = buildSearchIndex(getAllArticles());

afterEach(cleanup);

describe("HelpSearch", () => {
  it("shows the empty-search state for gibberish queries", () => {
    render(
      <NextIntlClientProvider locale="en" messages={messages}>
        <HelpSearch index={index} locale="en" />
      </NextIntlClientProvider>,
    );
    fireEvent.change(screen.getByRole("searchbox"), {
      target: { value: "zzzqqxnotarealterm" },
    });
    expect(screen.getByText(marketing.help.search.noResults)).toBeInTheDocument();
    expect(screen.getByText(marketing.help.search.noResultsHint)).toBeInTheDocument();
  });

  it("points no-results copy at the contact form when call/WhatsApp are unavailable", () => {
    render(
      <NextIntlClientProvider locale="en" messages={messages}>
        <HelpSearch index={index} locale="en" supportChannels={false} />
      </NextIntlClientProvider>,
    );
    fireEvent.change(screen.getByRole("searchbox"), {
      target: { value: "zzzqqxnotarealterm" },
    });
    expect(screen.getByText(marketing.help.search.noResultsHintNoPhone)).toBeInTheDocument();
    expect(screen.queryByText(marketing.help.search.noResultsHint)).not.toBeInTheDocument();
  });
});
