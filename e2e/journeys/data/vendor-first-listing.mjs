/** Approved vendor with no listings yet — first attach + publish. */
export const PRODUCT_ID = "0a000000-0000-4000-8000-00000000f101";
export const PRODUCT_TITLE = "Journey USB cable";
export const LISTING_ID = "0e000000-0000-4000-8000-00000000f101";
const CATEGORY_ID = "0a000000-0000-4000-8000-00000000c901";

export function createRoutes() {
  let listingCount = 0;

  const kycStatus = () => [
    200,
    {
      application_status: "approved",
      vendor_status: "active",
      kyc_tier: 1,
      kyc_record_id: "kyc-journey-first",
      kyc_record_status: "approved",
      tier: 1,
      doc_storage_paths: ["kyc/nrc.pdf", "kyc/selfie.jpg"],
      momo_name_match: null,
      reviewer_notes: null,
      archetype: "electronics",
      business_archetype: "electronics",
      business_name: "Journey First Shop",
      vendor_id: "0b000000-0000-4000-8000-00000000f101",
      capabilities: { wholesale: false, organise_events: false, directory_verified: false },
    },
  ];

  return [
    ["GET", /^\/kyc\/status$/, kycStatus],
    [
      "GET",
      /^\/vendor\/listings$/,
      () => [200, listingCount === 0 ? [] : [{ id: LISTING_ID, title: PRODUCT_TITLE, status: "in_review" }]],
    ],
    [
      "GET",
      /^\/vendor\/listings\/canonical-search$/,
      ({ url }) => {
        const q = (url.searchParams.get("q") ?? "").trim().toLowerCase();
        const suggestions =
          q.length >= 2 && PRODUCT_TITLE.toLowerCase().includes(q)
            ? [{ title: PRODUCT_TITLE, entity_kind: "product", entity_id: PRODUCT_ID }]
            : [];
        return [200, { query: url.searchParams.get("q"), suggestions }];
      },
    ],
    [
      "GET",
      new RegExp(`^/vendor/listings/canonical/${PRODUCT_ID}$`),
      () => [
        200,
        {
          product_id: PRODUCT_ID,
          name: PRODUCT_TITLE,
          brand: "Journey",
          spec: { length: "1m" },
          category_id: CATEGORY_ID,
          category_name: "Electronics",
          product_class: "C",
          commission: {
            category_key: "electronics",
            rate_bps: 800,
            rate_percent: 8,
          },
        },
      ],
    ],
    [
      "GET",
      /^\/vendor\/plan$/,
      () => [200, { enabled: false, plan: null, listing_count: listingCount }],
    ],
    [
      "POST",
      /^\/vendor\/listings$/,
      ({ body }) => {
        listingCount += 1;
        const published = body?.publish === true;
        return [
          201,
          {
            listing_id: LISTING_ID,
            mode: body?.mode ?? "attach",
            status: published ? "in_review" : "draft",
            product_id: PRODUCT_ID,
            product_status: "active",
            commission: {
              category_key: "electronics",
              rate_bps: 800,
              rate_percent: 8,
            },
            requires_evidence: false,
            next_action: published ? "await_moderation" : null,
          },
        ];
      },
    ],
    [
      "GET",
      new RegExp(`^/vendor/listings/${LISTING_ID}$`),
      () => [
        200,
        {
          id: LISTING_ID,
          title: PRODUCT_TITLE,
          status: "in_review",
          price_ngwee: 12_500,
          product_id: PRODUCT_ID,
          images: [],
        },
      ],
    ],
    [
      "GET",
      new RegExp(`^/vendor/listings/${LISTING_ID}/stock$`),
      () => [
        200,
        { stock_mode: "tracked", stock_qty: 1, reserved_qty: 0, available_qty: 1 },
      ],
    ],
  ];
}