#!/usr/bin/env node
/** Loopback stand-in for GET /events/{slug} used in #1358 next start proof. */
import { createServer } from "node:http";

const PORT = Number(process.env.MOCK_PORT ?? 8765);
const KNOWN_SLUG = "fake-qa-event-launch-expo";

const knownEvent = {
  id: "e10000000-0000-4000-8000-00000000fake",
  slug: KNOWN_SLUG,
  title: "Fake QA launch expo",
  description: null,
  venue: "Fake QA expo hall",
  lat: -15.4067,
  lng: 28.2871,
  landmark: "Opposite fake QA gate",
  images: [],
  instances: [
    {
      id: "e20000000-0000-4000-8000-00000000fake",
      starts_at: "2030-06-19T17:00:00Z",
      ends_at: "2030-06-19T21:00:00Z",
      capacity: 200,
      spots_sold: 0,
      spots_remaining: 200,
      is_sold_out: false,
    },
  ],
  ticket_types: [
    {
      id: "e30000000-0000-4000-8000-00000000fake",
      kind: "fixed",
      name: "Fake general admission",
      price_ngwee: 15000,
      qty_cap: 200,
      tickets_sold: 0,
      is_sold_out: false,
      is_free: false,
      attendee_named: false,
      early_bird_price_ngwee: null,
      early_bird_until: null,
      tiers: [],
      perks: null,
    },
  ],
  min_price_ngwee: 15000,
  is_free: false,
  is_sold_out: false,
  platform_fee_payer: "organiser",
  platform_fee_bps: 500,
  visibility: "public",
  refund_policy_key: null,
  organiser: {
    id: "b10000000-0000-4000-8000-00000000fake",
    slug: "fake-qa-vendor-apr",
    display_name: "Fake QA vendor",
    preferred_badge: false,
    landmark: null,
    logo_url: null,
    description: null,
  },
};

const server = createServer((req, res) => {
  const url = new URL(req.url ?? "/", `http://127.0.0.1:${PORT}`);
  if (req.method === "GET" && url.pathname === "/public/config/storefront") {
    process.stdout.write("[mock] GET /public/config/storefront -> 200\n");
    res.writeHead(200, { "content-type": "application/json" });
    res.end(JSON.stringify({ events_live: true, services_live: true }));
    return;
  }

  const match = url.pathname.match(/^\/events\/([^/]+)$/);
  if (req.method !== "GET" || !match) {
    process.stdout.write(`[mock] ${req.method} ${url.pathname} -> 404\n`);
    res.writeHead(404, { "content-type": "application/json" });
    res.end(JSON.stringify({ detail: "Not Found" }));
    return;
  }
  const slug = decodeURIComponent(match[1]);
  if (slug === KNOWN_SLUG) {
    process.stdout.write(`[mock] GET /events/${slug} -> 200\n`);
    res.writeHead(200, { "content-type": "application/json" });
    res.end(JSON.stringify(knownEvent));
    return;
  }
  process.stdout.write(`[mock] GET /events/${slug} -> 404\n`);
  res.writeHead(404, { "content-type": "application/json" });
  res.end(JSON.stringify({ detail: "Event not found" }));
});

server.listen(PORT, "127.0.0.1", () => {
  process.stderr.write(`#1358 event mock listening on http://127.0.0.1:${PORT}\n`);
});