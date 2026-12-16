/** True once a delivery order has nothing left to pay or hand over (#1601). */
export function isDeliveryFinished(
  orderStatus: string,
  courierStatus: string | null | undefined,
): boolean {
  return (
    courierStatus === "delivered" ||
    courierStatus === "cancelled" ||
    ["delivered", "completed", "cancelled"].includes(orderStatus)
  );
}
