/** One cash order waiting for the phone call before it can be sent. */
export const ORDER_ID = "0d000000-0000-4000-8000-000000000002";

export function createRoutes() {
  const order = {
    id: ORDER_ID,
    status: "placed",
    fulfilment: "delivery",
    cod: true,
    cod_phone_confirmed_at: null,
    cod_phone_confirmed_by: null,
    delivery_fee_ngwee: 3000,
    checkout_group_id: "0c000000-0000-4000-8000-000000000001",
    vendor_id: "0b000000-0000-4000-8000-000000000001",
    vendor_display_name: "Journey shop",
    vendor_slug: "journey-shop",
    customer_id: "a1000000-0000-4000-8000-000000000001",
    customer_phone: "+260970000001",
    checkout_contact_phone: "+260970000001",
    customer_display_name: "Journey buyer",
    created_at: "2026-12-01T08:00:00Z",
    items: [
      {
        id: "i1",
        title_snapshot: "Journey kettle",
        item_kind: "listing",
        qty: 1,
        unit_price_ngwee: 25000,
      },
    ],
    payments: [],
    ledger: [],
    timeline: [],
  };
  const waiting = () =>
    order.cod_phone_confirmed_at
      ? []
      : [
          {
            order_id: ORDER_ID,
            order_status: order.status,
            total_ngwee: 28000,
            vendor_display_name: order.vendor_display_name,
            placed_at: order.created_at,
          },
        ];
  return [
    [
      "GET",
      /^\/admin\/me\/permissions$/,
      () => [200, { permissions: [], can_manage_roles: true, unrestricted: true }],
    ],
    ["GET", /^\/admin\/boards\/cod-confirm-calls$/, () => [200, { items: waiting() }]],
    ["GET", new RegExp(`^/admin/orders/${ORDER_ID}$`), () => [200, order]],
    [
      "POST",
      new RegExp(`^/admin/orders/${ORDER_ID}/cod/confirm-phone$`),
      () => {
        order.cod_phone_confirmed_at = "2026-12-01T09:00:00Z";
        order.cod_phone_confirmed_by = "a1000000-0000-4000-8000-000000000009";
        return [200, { order_id: ORDER_ID }];
      },
    ],
  ];
}
