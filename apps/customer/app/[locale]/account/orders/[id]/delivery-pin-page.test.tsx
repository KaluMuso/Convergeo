// @vitest-environment jsdom
import { renderToString } from "react-dom/server";
import { beforeEach, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({
  order: {} as Record<string, unknown>,
  dispatch: null as unknown,
  getDeliveryPin: vi.fn(),
}));

vi.mock("../../../../../lib/customer-session", () => ({
  useSession: () => ({ session: { access_token: "t" }, loading: false }),
}));
vi.mock("../../_components/account-list-server", () => ({
  getAccountListSession: async () => ({ accountId: "A", accessToken: "t" }),
}));
vi.mock("../../_components/account-list-boundary", () => ({
  AccountListBoundary: ({ children }: { children: React.ReactNode }) => children,
}));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ refresh: () => undefined }),
  notFound: () => {
    throw new Error("notFound");
  },
}));
vi.mock("next-intl/server", () => ({
  getMessages: async () => ({}),
  getRequestConfig: (config: unknown) => config,
  setRequestLocale: () => undefined,
}));
vi.mock("next-intl", () => ({
  createTranslator: () => Object.assign((key: string) => key, { raw: (key: string) => key }),
}));
vi.mock("../_components/orders-api", () => ({
  createOrdersApiClient: () => ({
    getOrder: async () => api.order,
    getDelivery: async () => ({ enabled: Boolean(api.dispatch), dispatch: api.dispatch }),
    getDeliveryPin: api.getDeliveryPin,
  }),
}));

import OrderDetailPage from "./page";

const PIN = "4821";
const html = async () =>
  renderToString(await OrderDetailPage({ params: Promise.resolve({ locale: "en", id: "o1" }) }));

beforeEach(() => {
  api.dispatch = null;
  api.getDeliveryPin.mockReset().mockResolvedValue({ pin: PIN });
  api.order = {
    id: "o1",
    vendor_name: "Shop",
    status: "shipped",
    fulfilment: "delivery",
    paid: true,
    payment_mode: "prepaid",
    delivery_fee_ngwee: 0,
    subtotal_ngwee: 1000,
    total_ngwee: 1000,
    items: [],
    timeline: [],
    pickup: null,
    invoice: null,
    related_orders: [],
  };
});

it("offers the PIN for a delivery the shop makes, without putting it in the page", async () => {
  const page = await html();
  expect(page).toContain('data-testid="delivery-pin"');
  expect(page).not.toContain(PIN);
});

it.each([
  ["not sent yet", { status: "processing" }],
  ["already delivered", { status: "delivered" }],
  ["collected at the shop", { fulfilment: "pickup" }],
])("asks for no PIN when the order is %s", async (_name, change) => {
  Object.assign(api.order, change);
  expect(await html()).not.toContain('data-testid="delivery-pin"');
  expect(api.getDeliveryPin).not.toHaveBeenCalled();
});

it("shows only the courier's own code when the API says a courier delivers", async () => {
  api.dispatch = { status: "picked_up", courier_name: "R", timeline: [], cod_amount_ngwee: 0 };
  api.getDeliveryPin.mockResolvedValue({ pin: null });
  const page = await html();
  expect(page).toContain('data-testid="courier-delivery"');
  expect(page).not.toContain('data-testid="delivery-pin"');
});

it("shows the order as before when it has no PIN or the PIN check fails", async () => {
  api.getDeliveryPin.mockResolvedValueOnce({ pin: null });
  expect(await html()).not.toContain('data-testid="delivery-pin"');
  api.getDeliveryPin.mockRejectedValueOnce(new Error("offline"));
  const page = await html();
  expect(page).not.toContain('data-testid="delivery-pin"');
  expect(page).toContain("detail.vendor");
});

it("explains, without a tap, that the PIN stopped working after too many wrong tries", async () => {
  api.getDeliveryPin.mockResolvedValue({ pin: null, needs_review: true });
  const page = await html();
  expect(page).toContain("deliveryPin.needsReview");
  expect(page).not.toContain("deliveryPin.body");
  expect(page).not.toContain("deliveryPin.someoneElse");
  expect(page).not.toContain("deliveryPin.show");
});
