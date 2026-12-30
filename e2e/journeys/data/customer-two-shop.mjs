import { PUBLIC_AREAS_ROUTE } from "./journey-public-routes.mjs";

/** Two shops in one cart — checkout splits into two vendor orders. */
export const SLUG_A = "journey-mug";
export const SLUG_B = "journey-spoon";
export const TITLE_A = "Journey mug";
export const TITLE_B = "Journey spoon";
export const PRICE_A_NGWEE = 15_000;
export const PRICE_B_NGWEE = 10_000;
export const DELIVERY_A_NGWEE = 3_000;
export const DELIVERY_B_NGWEE = 0;
export const GROUP_ID = "0c000000-0000-4000-8000-00000000aa01";

const LISTING_A = "0e000000-0000-4000-8000-0000000000a1";
const LISTING_B = "0e000000-0000-4000-8000-0000000000b1";
export const VENDOR_A = "0b000000-0000-4000-8000-0000000000a1";
export const VENDOR_B = "0b000000-0000-4000-8000-0000000000b1";
const ORDER_A = "0d000000-0000-4000-8000-0000000000a1";
const ORDER_B = "0d000000-0000-4000-8000-0000000000b1";
const ORDER_SUBTOTAL = PRICE_A_NGWEE + PRICE_B_NGWEE;
const ORDER_TOTAL = ORDER_SUBTOTAL + DELIVERY_A_NGWEE;

export function createRoutes() {
  const cartLines = [];
  let ordered = false;
  let lastPlacedOrders = [];

  const lineFor = (listingId) => {
    if (listingId === LISTING_A) {
      return {
        id: "0f000000-0000-4000-8000-0000000000a1",
        listing_id: LISTING_A,
        vendor_id: VENDOR_A,
        qty: 1,
        unit_price_ngwee: PRICE_A_NGWEE,
        wholesale: false,
        line_total_ngwee: PRICE_A_NGWEE,
        title_override: TITLE_A,
      };
    }
    return {
      id: "0f000000-0000-4000-8000-0000000000b1",
      listing_id: LISTING_B,
      vendor_id: VENDOR_B,
      qty: 1,
      unit_price_ngwee: PRICE_B_NGWEE,
      wholesale: false,
      line_total_ngwee: PRICE_B_NGWEE,
      title_override: TITLE_B,
    };
  };

  const groups = () => {
    const byVendor = new Map();
    for (const listingId of cartLines) {
      const line = lineFor(listingId);
      const group = byVendor.get(line.vendor_id) ?? {
        vendor_id: line.vendor_id,
        vendor_name: line.vendor_id === VENDOR_A ? "Journey market mug" : "Journey spoon shop",
        subtotal_ngwee: 0,
        delivery_eligible: line.vendor_id === VENDOR_A,
        items: [],
      };
      group.items.push(line);
      group.subtotal_ngwee += line.line_total_ngwee;
      byVendor.set(line.vendor_id, group);
    }
    return [...byVendor.values()];
  };

  const subtotal = () =>
    cartLines.reduce((sum, id) => sum + lineFor(id).line_total_ngwee, 0);

  const cart = () => [
    200,
    {
      cart_id: "cart-two-shop",
      items: cartLines.map(lineFor),
      vendor_groups: groups(),
      subtotal_ngwee: subtotal(),
      conflicts: [],
      notices: [],
      online_payments_open: true,
    },
  ];

  const deliveryTotal = () => (cartLines.includes(LISTING_A) ? DELIVERY_A_NGWEE : 0);
  const total = () => subtotal() + deliveryTotal();

  const paymentOptions = () => ({
    session_id: GROUP_ID,
    subtotal_ngwee: subtotal(),
    delivery_fee_ngwee: deliveryTotal(),
    total_ngwee: total(),
    cod_cap_ngwee: 50_000,
    cod_eligible: true,
    available_methods: ["momo", "card", "cod"],
  });

  /** Refuse checkout when totals are frozen at zero or do not match the seeded prices. */
  const rejectBadTotals = () => {
    if (cartLines.length === 0) {
      return null;
    }
    const computed = total();
    if (computed <= 0) {
      return [
        422,
        {
          error: {
            code: "journey_stub.zero_total",
            message: "Payment step cannot approve a zero-total checkout",
          },
        },
      ];
    }
    if (cartLines.length >= 2 && computed !== ORDER_TOTAL) {
      return [
        422,
        {
          error: {
            code: "journey_stub.total_mismatch",
            message: `Expected total ${ORDER_TOTAL} ngwee, got ${computed}`,
          },
        },
      ];
    }
    return null;
  };

  const vendorStub = (vendorId, name, slug) => ({
    id: vendorId,
    slug,
    display_name: name,
    preferred_badge: false,
    rating_avg: null,
    rating_count: 0,
    location: { landmark: "Journey test row", lat: -15.4, lng: 28.3 },
  });

  const productRoute = (slug, title, listingId, price, vendor) => [
    "GET",
    new RegExp(`^/products/${slug}$`),
    () => [
      200,
      {
        id: `prod-${slug}`,
        name: title,
        slug,
        brand: null,
        description: "Synthetic two-shop journey product.",
        spec: {},
        category_id: "0a000000-0000-4000-8000-000000000099",
        images: [],
        listing_count: 1,
        listings: [
          {
            id: listingId,
            title,
            price_ngwee: price,
            condition: "new",
            stock_mode: "tracked",
            stock_qty: 4,
            moq: 1,
            wholesale: false,
            in_stock: true,
            vendor: vendorStub(vendor.id, vendor.name, vendor.slug),
            images: [],
          },
        ],
      },
    ],
  ];

  const routes = [
    PUBLIC_AREAS_ROUTE,
    [
      "GET",
      /^\/search$/,
      ({ url }) => {
        const q = (url.searchParams.get("q") ?? "").toLowerCase();
        const hits = [];
        if (q.includes("mug")) {
          hits.push({
            id: "hit-a",
            entity_kind: "product",
            entity_id: "prod-journey-mug",
            title: TITLE_A,
            slug: SLUG_A,
            price_min_ngwee: PRICE_A_NGWEE,
            price_max_ngwee: PRICE_A_NGWEE,
            rrf_score: 1,
          });
        }
        if (q.includes("spoon")) {
          hits.push({
            id: "hit-b",
            entity_kind: "product",
            entity_id: "prod-journey-spoon",
            title: TITLE_B,
            slug: SLUG_B,
            price_min_ngwee: PRICE_B_NGWEE,
            price_max_ngwee: PRICE_B_NGWEE,
            rrf_score: 1,
          });
        }
        return [
          200,
          {
            query: url.searchParams.get("q"),
            expanded_query: url.searchParams.get("q"),
            page: 1,
            page_size: 20,
            total: hits.length,
            degraded: false,
            kind_totals: {
              all: hits.length,
              products: hits.length,
              services: 0,
              events: 0,
              vendors: 0,
            },
            results: hits,
          },
        ];
      },
    ],
    productRoute(SLUG_A, TITLE_A, LISTING_A, PRICE_A_NGWEE, {
      id: VENDOR_A,
      name: "Journey market mug",
      slug: "journey-mug-shop",
    }),
    productRoute(SLUG_B, TITLE_B, LISTING_B, PRICE_B_NGWEE, {
      id: VENDOR_B,
      name: "Journey spoon shop",
      slug: "journey-spoon-shop",
    }),
    ["GET", /^\/products\/listings\/[^/]+\/pickup-locations$/, () => [200, { branch_tracked: false, locations: [] }]],
    ["GET", /^\/cart$/, cart],
    ["POST", /^\/cart\/revalidate$/, () => [200, { notices: [] }]],
    ["POST", /^\/cart\/merge$/, () => [204]],
    [
      "POST",
      /^\/cart\/items$/,
      ({ body }) => {
        const id = body?.listing_id;
        if (id === LISTING_A || id === LISTING_B) {
          if (!cartLines.includes(id)) cartLines.push(id);
        }
        return cart();
      },
    ],
    ["POST", /^\/checkout\/steps\/contact$/, () => [200, { verified: true, skipped: true }]],
    [
      "POST",
      /^\/checkout\/session$/,
      () => [
        200,
        {
          session_id: GROUP_ID,
          expires_at: new Date(Date.now() + 15 * 60_000).toISOString(),
          reservation_ttl_min: 15,
          subtotal_ngwee: subtotal(),
          contact_skipped: true,
          vendor_groups: groups().map((group) => ({
            ...group,
            pickup_location: { landmark: "Journey test row", lat: -15.4, lng: 28.3, hours: {} },
          })),
        },
      ],
    ],
    ["POST", /^\/account\/addresses$/, () => [201, { id: "address-1" }]],
    [
      "POST",
      /^\/checkout\/steps\/fulfilment$/,
      ({ body }) => [
        200,
        {
          subtotal_ngwee: subtotal(),
          delivery_fee_ngwee: deliveryTotal(),
          total_ngwee: total(),
          groups: body.groups.map((chosen) => ({
            vendor_id: chosen.vendor_id,
            fulfilment: chosen.fulfilment,
            delivery_zone: chosen.fulfilment === "delivery" ? "lusaka" : null,
            delivery_fee_ngwee:
              chosen.vendor_id === VENDOR_A && chosen.fulfilment === "delivery"
                ? DELIVERY_A_NGWEE
                : 0,
            subtotal_ngwee:
              chosen.vendor_id === VENDOR_A ? PRICE_A_NGWEE : PRICE_B_NGWEE,
          })),
        },
      ],
    ],
    [
      "GET",
      /^\/checkout\/steps\/payment-options$/,
      () => {
        const bad = rejectBadTotals();
        if (bad) {
          return bad;
        }
        return [200, paymentOptions()];
      },
    ],
    [
      "POST",
      /^\/checkout\/steps\/payment$/,
      ({ body }) => {
        const bad = rejectBadTotals();
        if (bad) {
          return bad;
        }
        return [
          200,
          { ...paymentOptions(), method: body.method, rail: null, payer_number: null },
        ];
      },
    ],
    [
      "POST",
      /^\/orders$/,
      ({ body }) => {
        ordered = true;
        cartLines.length = 0;
        const vendorGroups = body.groups ?? [];
        const orders = vendorGroups.map((group) => {
          const isA = group.vendor_id === VENDOR_A;
          return {
            order_id: isA ? ORDER_A : ORDER_B,
            vendor_id: group.vendor_id,
            fulfilment: group.fulfilment,
            delivery_zone: group.delivery_zone ?? null,
            delivery_fee_ngwee: group.delivery_fee_ngwee ?? 0,
            subtotal_ngwee: isA ? PRICE_A_NGWEE : PRICE_B_NGWEE,
            cod: body.method === "cod",
            commission_snapshot: {},
            items: [
              {
                order_item_id: isA ? "oi-a" : "oi-b",
                listing_id: isA ? LISTING_A : LISTING_B,
                qty: 1,
                unit_price_ngwee: isA ? PRICE_A_NGWEE : PRICE_B_NGWEE,
                line_total_ngwee: isA ? PRICE_A_NGWEE : PRICE_B_NGWEE,
              },
            ],
          };
        });
        lastPlacedOrders = orders.map((order) => ({
          vendor_id: order.vendor_id,
          subtotal_ngwee: order.subtotal_ngwee,
          delivery_fee_ngwee: order.delivery_fee_ngwee,
          line_total_ngwee:
            order.subtotal_ngwee + (order.delivery_fee_ngwee ?? 0),
        }));
        return [
          201,
          {
            checkout_group_id: GROUP_ID,
            idempotency_key: body.idempotency_key ?? "journey-two-shop",
            status: "pending",
            subtotal_ngwee: ORDER_SUBTOTAL,
            delivery_fee_ngwee: DELIVERY_A_NGWEE,
            total_ngwee: ORDER_TOTAL,
            replayed: false,
            orders,
          },
        ];
      },
    ],
    [
      "GET",
      /^\/payments\/status$/,
      () =>
        ordered
          ? [
              200,
              {
                checkout_group_id: GROUP_ID,
                payment_id: null,
                status: "cod",
                amount_ngwee: ORDER_TOTAL,
                rail: null,
                cod: true,
                order_id: ORDER_A,
                payer_phone: null,
              },
            ]
          : [404, { error: { code: "not_found", message: "no order" } }],
    ],
  ];

  return {
    routes,
    state: () => ({
      placed_orders: lastPlacedOrders,
      checkout_total_ngwee: ORDER_TOTAL,
    }),
  };
}