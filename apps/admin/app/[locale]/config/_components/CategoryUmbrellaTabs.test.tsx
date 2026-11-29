// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CategoryUmbrellaTabs } from "./CategoryUmbrellaTabs";

Object.assign(globalThis, { IS_REACT_ACT_ENVIRONMENT: true });
vi.mock("next-intl", () => ({
  useTranslations: () => (key: string) => key,
}));

vi.mock("./CategoryTreeEditor", () => ({
  CategoryTreeEditor: () => <div data-testid="product-tree" />,
}));

vi.mock("./TaxonomyTreeEditor", () => ({
  TaxonomyTreeEditor: ({ umbrella }: { umbrella: string }) => (
    <div data-testid={`taxonomy-tree-${umbrella}`} />
  ),
}));

let root: Root | undefined;
let container: HTMLDivElement | undefined;

afterEach(async () => {
  await act(async () => root?.unmount());
  container?.remove();
});

describe("CategoryUmbrellaTabs", () => {
  it("renders product tree and switches to service taxonomy", async () => {
    container = document.createElement("div");
    document.body.append(container);
    root = createRoot(container);
    await act(async () => root?.render(<CategoryUmbrellaTabs />));

    expect(container.querySelector('[data-testid="product-tree"]')).toBeTruthy();
    const serviceTab = container.querySelector('[role="tab"]:nth-of-type(2)') as HTMLButtonElement;
    await act(async () => serviceTab.click());
    expect(container.querySelector('[data-testid="taxonomy-tree-service"]')).toBeTruthy();
  });
});
