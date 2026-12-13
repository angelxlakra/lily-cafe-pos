/** A day's sales at Mary's Kitchen: worked out from what was typed, never typed itself. */
export function salesMaths(orders: number, cash: number, upi: number, card: number) {
  const total = Math.round((cash + upi + card) * 100) / 100;
  // No orders: there is no average, not ₹0.
  const average = orders > 0 ? Math.round((total / orders) * 100) / 100 : null;
  return { total, average };
}
