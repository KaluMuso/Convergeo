import { describe, expect, it } from "vitest";

import { readAdminListUrl } from "../../_components/admin-list-kit/url-state";

import { disputeQueuePath } from "./DisputeQueue";

describe("disputeQueuePath", () => {
  it("sends the typed search to the server, URL-encoded", () => {
    const state = readAdminListUrl("?q=%2B260971234567&sort=value");
    expect(disputeQueuePath(state)).toBe("/admin/disputes?sort=value&q=%2B260971234567");
  });

  it("sends no q when the search is empty", () => {
    expect(disputeQueuePath(readAdminListUrl("?q=%20"))).toBe("/admin/disputes?sort=age");
  });
});
