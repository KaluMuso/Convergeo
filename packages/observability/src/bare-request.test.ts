import { describe, expect, it } from "vitest";

import { bareBreadcrumb, bareEvent, bareRequest } from "./bare-request";

describe("server report trimming", () => {
  it("keeps only the method and path of a request", () => {
    expect(bareRequest({ method: "GET", path: "/en/login?code=abc" })).toEqual({
      method: "GET",
      path: "/en/login",
      headers: {},
    });
  });

  it("removes what the SDK attached to an event's request", () => {
    const event = {
      message: "boom",
      request: {
        method: "GET",
        url: "http://shop.test/en/events?lat=-15.4&lng=28.3",
        query_string: "lat=-15.4&lng=28.3",
        headers: { referer: "http://shop.test/en/search?q=private" },
        data: "body",
      },
    };

    expect(bareEvent(event)).toEqual({
      message: "boom",
      request: { method: "GET", url: "http://shop.test/en/events" },
    });
    expect(bareEvent({ message: "no request" })).toEqual({ message: "no request" });
  });

  it("removes the query of an outgoing call from its breadcrumb", () => {
    const crumb = {
      category: "http",
      data: { url: "http://api.test/search?q=x", "http.query": "?q=x", status_code: 500 },
    };

    expect(bareBreadcrumb(crumb).data).toEqual({
      url: "http://api.test/search",
      status_code: 500,
    });
  });
});
