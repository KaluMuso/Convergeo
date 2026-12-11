import { describe, expect, it } from "vitest";

import { serviceActionLabel, serviceExperienceAction } from "./service-experience-action";

const labels = {
  book: "Book now",
  comingSoon: "Coming soon",
};

describe("serviceExperienceAction", () => {
  it("books when shell v2 and services are both live", () => {
    const action = serviceExperienceAction({ verticalShellV2: true, servicesLive: true });
    expect(action).toMatchObject({
      kind: "book",
      labelKey: "primaryAction.book",
      disabled: false,
    });
    expect(serviceActionLabel(action, labels)).toBe("Book now");
  });

  it("shows coming soon for the bookable archetype when services are not live", () => {
    const action = serviceExperienceAction({ verticalShellV2: true, servicesLive: false });
    expect(action).toMatchObject({
      kind: "coming_soon",
      labelKey: "primaryAction.comingSoon",
      disabled: true,
    });
    expect(serviceActionLabel(action, labels)).toBe("Coming soon");
  });

  it("shows coming soon when the shell v2 flag is off", () => {
    const action = serviceExperienceAction({ verticalShellV2: false, servicesLive: true });
    expect(action.kind).toBe("coming_soon");
    expect(action.disabled).toBe(true);
  });
});
