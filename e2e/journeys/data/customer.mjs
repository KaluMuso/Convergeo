/** One seeded product: found by search, added to the cart, paid in cash on delivery. */
export const SLUG = "journey-kettle";
export const TITLE = "Journey kettle";
export const PRICE_NGWEE = 25_000;
export const DELIVERY_NGWEE = 3_000;

const LISTING = "0e000000-0000-4000-8000-000000000001";
const VENDOR = "0b000000-0000-4000-8000-000000000001";
const GROUP = "0c000000-0000-4000-8000-000000000001";
const ORDER = "0d000000-0000-4000-8000-000000000003";

export function createRoutes() {
  let inCart = false;
  let ordered = false;

  const line = {
    id: "0f000000-0000-4000-8000-000000000001",
    listing_id: LISTING,
    vendor_id: VENDOR,
    qty: 1,
    unit_price_ngwee: PRICE_NGWEE,
    wholesale: false,
    line_total_ngwee: PRICE_NGWEE,
    title_override: TITLE,
  };
  const group = {
    vendor_id: VENDOR,
    vendor_name: "Journey shop",
    subtotal_ngwee: PRICE_NGWEE,
    delivery_eligible: true,
    items: [line],
  };
  const cart = () => [
    200,
    {
      cart_id: "cart-1",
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
    session_id: GROUP,
    subtotal_ngwee: PRICE_NGWEE,
    delivery_fee_ngwee: DELIVERY_NGWEE,
    total_ngwee: total,
    cod_cap_ngwee: 50_000,
    cod_eligible: true,
    available_methods: ["momo", "card", "cod"],
  };
  const vendor = {
    id: VENDOR,
    slug: "journey-shop",
    display_name: "Journey shop",
    preferred_badge: false,
    rating_avg: null,
    rating_count: 0,
    location: { landmark: "Journey market", lat: -15.4, lng: 28.3 },
  };

  return [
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
              id: "hit-1",
              entity_kind: "product",
              entity_id: "0a000000-0000-4000-8000-000000000001",
              title: TITLE,
              body: null,
              category_path: null,
              price_min_ngwee: PRICE_NGWEE,
              price_max_ngwee: PRICE_NGWEE,
              lat: null,
              lng: null,
              locale_terms: null,
              boost_signals: {},
              rrf_score: 1,
              slug: SLUG,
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
          id: "0a000000-0000-4000-8000-000000000001",
          name: TITLE,
          slug: SLUG,
          brand: null,
          description: "A kettle that only exists in this test.",
          spec: {},
          category_id: "0a000000-0000-4000-8000-000000000002",
          images: [],
          listing_count: 1,
          listings: [
            {
              id: LISTING,
              title: TITLE,
              price_ngwee: PRICE_NGWEE,
              condition: "new",
              stock_mode: "tracked",
              stock_qty: 5,
              moq: 1,
              wholesale: false,
              in_stock: true,
              vendor,
              images: [],
            },
          ],
        },
      ],
    ],
    [
      "GET",
      /^\/products\/listings\/[^/]+\/pickup-locations$/,
      () => [200, { branch_tracked: false, locations: [] }],
    ],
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
          session_id: GROUP,
          expires_at: new Date(Date.now() + 15 * 60_000).toISOString(),
          reservation_ttl_min: 15,
          subtotal_ngwee: PRICE_NGWEE,
          contact_skipped: true,
          vendor_groups: [
            {
              ...group,
              pickup_location: { landmark: "Journey market", lat: -15.4, lng: 28.3, hours: {} },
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
      ({ body }) => [200, { ...options, method: body.method, rail: null, payer_number: null }],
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
            checkout_group_id: GROUP,
            idempotency_key: "journey-key",
            status: "pending",
            total_ngwee: total,
            replayed: false,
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
                checkout_group_id: GROUP,
                payment_id: null,
                status: "cod",
                amount_ngwee: total,
                rail: null,
                cod: true,
                order_id: ORDER,
                payer_phone: null,
              },
            ]
          : [404, { error: { code: "not_found", message: "no order" } }],
    ],
  ];
}
