/** One placed cash order, moved along by the shop's own actions. */
export const ORDER_ID = "0d000000-0000-4000-8000-000000000001";

const NEXT = {
  confirm: { from: "placed", to: "confirmed", event: "confirm", actions: ["pack"] },
  pack: { from: "confirmed", to: "processing", event: "start_processing", actions: ["ship"] },
  ship: { from: "processing", to: "shipped", event: "ship", actions: [] },
};

export function createRoutes() {
  const order = {
    id: ORDER_ID,
    status: "placed",
    fulfilment: "delivery",
    cod: true,
    paid: false,
    delivery_fee_ngwee: 3000,
    created_at: "2026-12-01T08:00:00Z",
    customer_id: "a1000000-0000-4000-8000-000000000001",
    customer_phone: "+260970000001",
    cash_phone_confirm_pending: false,
    items: [{ id: "i1", title: "Journey kettle", qty: 1, unit_price_ngwee: 25000 }],
    timeline: [],
    available_actions: ["confirm", "reject"],
  };
  const act = (action) => () => {
    const step = NEXT[action];
    if (order.status !== step.from) {
      return [409, { error: { code: "order_invalid_transition", message: "wrong state" } }];
    }
    order.status = step.to;
    order.available_actions = step.actions;
    return [
      200,
      {
        order_id: ORDER_ID,
        from_status: step.from,
        to_status: step.to,
        event: step.event,
        available_actions: step.actions,
      },
    ];
  };
  const base = `/vendor/orders/${ORDER_ID}`;
  return [
    ["GET", new RegExp(`^${base}$`), () => [200, order]],
    ["GET", new RegExp(`^${base}/delivery$`), () => [200, { enabled: false, dispatch: null }]],
    ["POST", new RegExp(`^${base}/confirm$`), act("confirm")],
    ["POST", new RegExp(`^${base}/pack$`), act("pack")],
    ["POST", new RegExp(`^${base}/ship$`), act("ship")],
  ];
}
