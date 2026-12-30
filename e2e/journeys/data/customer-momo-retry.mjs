import { PUBLIC_AREAS_ROUTE } from "./journey-public-routes.mjs";

/** Single-item MoMo checkout: first payment fails, retry succeeds once. */
export const SLUG = "journey-lamp";
export const TITLE = "Journey lamp";
export const PRICE_NGWEE = 20_000;
export const DELIVERY_NGWEE = 3_000;
export const GROUP_ID = "0c000000-0000-4000-8000-00000000bb01";
export const ORDER_ID = "0d000000-0000-4000-8000-0000000000c1";
export const LISTING_ID = "0e000000-0000-4000-8000-0000000000c1";
const VENDOR_ID = "0b000000-0000-4000-8000-0000000000c1";

export function createRoutes() {
  let inCart = false;
  let ordered = false;
  let retryPosts = 0;
  let statusPolls = 0;
  let paid = false;
  let successArm = false;
  let stockQty = 5;

  const stateBag = {
    get order_count() {
      return ordered ? 1 : 0;
    },
    get payment_success_count() {
      return paid ? 1 : 0;
    },
    get stock_qty() {
      return stockQty;
    },
    get retry_posts() {
      return retryPosts;
    },
  };

  const line = {
    id: "0f000000-0000-4000-8000-0000000000c1",
    listing_id: LISTING_ID,
    vendor_id: VENDOR_ID,
    qty: 1,
    unit_price_ngwee: PRICE_NGWEE,
    wholesale: false,
    line_total_ngwee: PRICE_NGWEE,
    title_override: TITLE,
  };
  const group = {
    vendor_id: VENDOR_ID,
    vendor_name: "Journey lamp shop",
    subtotal_ngwee: PRICE_NGWEE,
    delivery_eligible: true,
    items: [line],
  };

  const cart = () => [
    200,
    {
      cart_id: "cart-momo-retry",
      items: inCart ? [line] : [],
      vendor_groups: inCart ? [group] : [],
      subtotal_ngwee: inCart ? PRICE_NGWEE : 0,
      conflicts: [],
      notices: [],
      online_payments_open: true,
    },
  ];

  const total = PRICE_NGWEE + DELIVERY_NGWEE;
  const options = {
    session_id: GROUP_ID,
    subtotal_ngwee: PRICE_NGWEE,
    delivery_fee_ngwee: DELIVERY_NGWEE,
    total_ngwee: total,
    cod_cap_ngwee: 50_000,
    cod_eligible: true,
    available_methods: ["momo", "card", "cod"],
  };

  const paymentStatus = () => {
    if (!ordered) {
      return [404, { error: { code: "not_found", message: "no order" } }];
    }
    statusPolls += 1;
    if (paid) {
      return [
        200,
        {
          checkout_group_id: GROUP_ID,
          payment_id: "pay-success-1",
          status: "success",
          amount_ngwee: total,
          rail: "mtn",
          cod: false,
          order_id: ORDER_ID,
          payer_phone: "+260970000001",
        },
      ];
    }
    if (successArm) {
      if (statusPolls >= 2) {
        paid = true;
        stockQty -= 1;
        successArm = false;
        return [
          200,
          {
            checkout_group_id: GROUP_ID,
            payment_id: "pay-success-1",
            status: "success",
            amount_ngwee: total,
            rail: "mtn",
            cod: false,
            order_id: ORDER_ID,
            payer_phone: "+260970000001",
          },
        ];
      }
      return [
        200,
        {
          checkout_group_id: GROUP_ID,
          payment_id: "pay-pending-2",
          status: "initiated",
          amount_ngwee: total,
          rail: "mtn",
          cod: false,
          order_id: ORDER_ID,
          payer_phone: "+260970000001",
        },
      ];
    }
    if (retryPosts >= 1 && statusPolls > 3) {
      return [
        200,
        {
          checkout_group_id: GROUP_ID,
          payment_id: "pay-failed-1",
          status: "failed",
          amount_ngwee: total,
          rail: "mtn",
          cod: false,
          order_id: ORDER_ID,
          payer_phone: "+260970000001",
        },
      ];
    }
    return [
      200,
      {
        checkout_group_id: GROUP_ID,
        payment_id: retryPosts >= 1 ? "pay-pending-1" : null,
        status: "initiated",
        amount_ngwee: total,
        rail: "mtn",
        cod: false,
        order_id: ORDER_ID,
        payer_phone: "+260970000001",
      },
    ];
  };

  const routes = [
    PUBLIC_AREAS_ROUTE,
    [
      "GET",
      /^\/search$/,
      ({ url }) => [
        200,
        {
          query: url.searchParams.get("q"),
          expanded_query: url.searchParams.get("q"),
          page: 1,
          page_size: 20,
          total: 1,
          degraded: false,
          kind_totals: { all: 1, products: 1, services: 0, events: 0, vendors: 0 },
          results: [
            {
              id: "hit-lamp",
              entity_kind: "product",
              entity_id: "prod-journey-lamp",
              title: TITLE,
              slug: SLUG,
              price_min_ngwee: PRICE_NGWEE,
              price_max_ngwee: PRICE_NGWEE,
              rrf_score: 1,
            },
          ],
        },
      ],
    ],
    [
      "GET",
      new RegExp(`^/products/${SLUG}$`),
      () => [
        200,
        {
          id: "prod-journey-lamp",
          name: TITLE,
          slug: SLUG,
          brand: null,
          description: "A lamp for the MoMo retry journey.",
          spec: {},
          category_id: "0a000000-0000-4000-8000-000000000002",
          images: [],
          listing_count: 1,
          listings: [
            {
              id: LISTING_ID,
              title: TITLE,
              price_ngwee: PRICE_NGWEE,
              condition: "new",
              stock_mode: "tracked",
              stock_qty: stockQty,
              moq: 1,
              wholesale: false,
              in_stock: stockQty > 0,
              vendor: {
                id: VENDOR_ID,
                slug: "journey-lamp-shop",
                display_name: "Journey lamp shop",
                preferred_badge: false,
                rating_avg: null,
                rating_count: 0,
                location: { landmark: "Journey row", lat: -15.4, lng: 28.3 },
              },
              images: [],
            },
          ],
        },
      ],
    ],
    ["GET", /^\/products\/listings\/[^/]+\/pickup-locations$/, () => [200, { branch_tracked: false, locations: [] }]],
    ["GET", /^\/cart$/, cart],
    ["POST", /^\/cart\/revalidate$/, () => [200, { notices: [] }]],
    ["POST", /^\/cart\/merge$/, () => [204]],
    [
      "POST",
      /^\/cart\/items$/,
      () => {
        inCart = true;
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
          subtotal_ngwee: PRICE_NGWEE,
          contact_skipped: true,
          vendor_groups: [
            {
              ...group,
              pickup_location: { landmark: "Journey row", lat: -15.4, lng: 28.3, hours: {} },
            },
          ],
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
          subtotal_ngwee: PRICE_NGWEE,
          delivery_fee_ngwee: DELIVERY_NGWEE,
          total_ngwee: total,
          groups: body.groups.map((chosen) => ({
            vendor_id: chosen.vendor_id,
            fulfilment: chosen.fulfilment,
            delivery_zone: "lusaka",
            delivery_fee_ngwee: DELIVERY_NGWEE,
            subtotal_ngwee: PRICE_NGWEE,
          })),
        },
      ],
    ],
    ["GET", /^\/checkout\/steps\/payment-options$/, () => [200, options]],
    [
      "POST",
      /^\/checkout\/steps\/payment$/,
      ({ body }) => [200, { ...options, method: body.method, rail: body.rail, payer_number: body.payer_number }],
    ],
    [
      "POST",
      /^\/orders$/,
      () => {
        ordered = true;
        inCart = false;
        return [
          201,
          {
            checkout_group_id: GROUP_ID,
            idempotency_key: "journey-momo",
            status: "pending",
            subtotal_ngwee: PRICE_NGWEE,
            delivery_fee_ngwee: DELIVERY_NGWEE,
            total_ngwee: total,
            replayed: false,
            orders: [
              {
                order_id: ORDER_ID,
                vendor_id: VENDOR_ID,
                fulfilment: "delivery",
                delivery_zone: "lusaka",
                delivery_fee_ngwee: DELIVERY_NGWEE,
                subtotal_ngwee: PRICE_NGWEE,
                cod: false,
                commission_snapshot: {},
                items: [
                  {
                    order_item_id: "oi-lamp",
                    listing_id: LISTING_ID,
                    qty: 1,
                    unit_price_ngwee: PRICE_NGWEE,
                    line_total_ngwee: PRICE_NGWEE,
                  },
                ],
              },
            ],
          },
        ];
      },
    ],
    [
      "POST",
      /^\/payments\/retry$/,
      () => {
        retryPosts += 1;
        statusPolls = 0;
        if (retryPosts >= 2) {
          successArm = true;
          return [
            200,
            { payment_id: "pay-pending-2", status: "initiated", order_count: 1 },
          ];
        }
        return [200, { payment_id: "pay-pending-1", status: "initiated", order_count: 1 }];
      },
    ],
    ["GET", /^\/payments\/status$/, paymentStatus],
    [
      "GET",
      new RegExp(`^/account/orders/${ORDER_ID}$`),
      () => [
        200,
        {
          id: ORDER_ID,
          checkout_group_id: GROUP_ID,
          vendor_id: VENDOR_ID,
          vendor_name: "Journey lamp shop",
          status: paid ? "paid" : "pending",
          fulfilment: "delivery",
          cod: false,
          paid,
          payment_mode: "prepaid",
          delivery_fee_ngwee: DELIVERY_NGWEE,
          subtotal_ngwee: PRICE_NGWEE,
          total_ngwee: total,
          created_at: "2026-12-01T10:00:00Z",
          items: [
            {
              id: "oi-lamp-view",
              title: TITLE,
              qty: 1,
              unit_price_ngwee: PRICE_NGWEE,
            },
          ],
          timeline: [
            { step_key: "placed", state: "completed", occurred_at: "2026-12-01T10:00:00Z", escrow_copy_key: "held" },
            {
              step_key: "payment_held",
              state: paid ? "completed" : "current",
              occurred_at: paid ? "2026-12-01T10:01:00Z" : null,
              escrow_copy_key: "held",
            },
            {
              step_key: "confirmed",
              state: paid ? "upcoming" : "skipped",
              occurred_at: null,
              escrow_copy_key: "held",
            },
          ],
          pickup: null,
          invoice: { invoice_id: null, download_url: null, stub: true },
          related_orders: [],
        },
      ],
    ],
    ["GET", new RegExp(`^/account/orders/${ORDER_ID}/delivery$`), () => [200, { enabled: false }]],
  ];

  return {
    routes,
    state: () => stateBag,
  };
}