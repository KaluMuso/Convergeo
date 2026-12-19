// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import account from "../../../../../../packages/i18n/messages/en/account.json";

vi.mock("./account-api", () => ({
  createAccountApiClient: () => ({
    putBirthday: vi.fn(),
    deleteBirthday: vi.fn(),
  }),
}));

import { BirthdayForm, type BirthdayLabels } from "./birthday-form";

const labels = account.birthday as BirthdayLabels;

afterEach(() => cleanup());

describe("BirthdayForm (birthday_greetings flag ON)", () => {
  it("renders the consent flow when no birthday is stored yet", () => {
    render(<BirthdayForm accessToken="tok" labels={labels} initial={null} />);
    expect(screen.getByRole("heading", { name: labels.title })).toBeInTheDocument();
    expect(screen.getByLabelText(labels.day)).toBeInTheDocument();
    expect(screen.getByLabelText(labels.month)).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: labels.consent })).not.toBeChecked();
    expect(screen.getByRole("checkbox", { name: labels.adult })).not.toBeChecked();
    expect(screen.getByRole("button", { name: labels.save })).toBeInTheDocument();
  });
});
