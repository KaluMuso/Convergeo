// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";

import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

afterEach(() => {
  cleanup();
});

import { Button } from "./button";

describe("Button", () => {
  it("fires onClick when clicked", async () => {
    const user = userEvent.setup();
    const onClick = vi.fn();

    render(
      <Button loadingLabel="loading.action" onClick={onClick}>
        action.submit
      </Button>,
    );

    await user.click(screen.getByRole("button", { name: "action.submit" }));
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it("does not fire onClick when disabled", async () => {
    const user = userEvent.setup();
    const onClick = vi.fn();

    render(
      <Button loadingLabel="loading.action" disabled onClick={onClick}>
        action.submit
      </Button>,
    );

    await user.click(screen.getByRole("button", { name: "action.submit" }));
    expect(onClick).not.toHaveBeenCalled();
  });

  it("suppresses click and sets aria-busy when loading", async () => {
    const user = userEvent.setup();
    const onClick = vi.fn();

    render(
      <Button loading loadingLabel="loading.action" onClick={onClick}>
        action.submit
      </Button>,
    );

    const button = screen.getByRole("button");
    expect(button).toHaveAttribute("aria-busy", "true");
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(button).not.toBeDisabled();
    expect(button).toHaveAccessibleName("loading.action");

    await user.click(button);
    expect(onClick).not.toHaveBeenCalled();
  });

  it("renders the onPanel variant with the panel class", () => {
    render(
      <Button variant="onPanel" loadingLabel="loading.action">
        action.sell
      </Button>,
    );
    expect(screen.getByRole("button")).toHaveClass("v-btn-on-panel");
  });

  it("does not submit its form while loading", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn((e: { preventDefault: () => void }) => e.preventDefault());
    render(
      <form onSubmit={onSubmit}>
        <Button type="submit" loading loadingLabel="loading.action">
          action.submit
        </Button>
      </form>,
    );
    const button = screen.getByRole("button");
    button.focus();
    await user.keyboard("{Enter}");
    await user.keyboard(" ");
    await user.click(button);
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("keeps keyboard focus when it becomes loading", () => {
    const { rerender } = render(<Button loadingLabel="loading.action">action.submit</Button>);
    const button = screen.getByRole("button");
    button.focus();
    rerender(
      <Button loading loadingLabel="loading.action">
        action.submit
      </Button>,
    );
    expect(button).toHaveFocus();
  });

  it("is keyboard operable with Enter and Space", async () => {
    const user = userEvent.setup();
    const onClick = vi.fn();

    render(
      <Button loadingLabel="loading.action" onClick={onClick}>
        action.submit
      </Button>,
    );

    await user.tab();
    const button = screen.getByRole("button", { name: "action.submit" });
    expect(button).toHaveFocus();
    await user.keyboard("{Enter}");
    await user.keyboard(" ");
    expect(onClick).toHaveBeenCalledTimes(2);
  });

  it("keeps sm size at a 44px minimum touch target", () => {
    render(
      <Button size="sm" loadingLabel="loading.action">
        action.sm
      </Button>,
    );
    expect(screen.getByRole("button", { name: "action.sm" })).toHaveClass("min-h-11");
  });
});
