// Pure helpers for the end-of-count order messages. Tested in tests/orderMessage.test.ts.
//
// Low stock exists to drive ordering: each vendor's everyday and low items
// become one paste-ready message, with the rest of what they sell to add from.
// Due items with no vendor collect under "Unassigned" at the bottom: still
// visible, still orderable. Quantities are suggestions to edit, never a
// calculation to trust.

export interface OrderItem {
  id: number;
  name: string;
  unit: string;
  current_quantity: number | string;
  min_threshold: number | string;
  count_mode: 'number' | 'presence';
  is_active: boolean;
  is_low_stock: boolean;
  default_vendor_id?: number | null;
  daily_qty?: number | string | null;
  daily_marys_qty?: number | string | null;
}

export interface OrderVendor {
  id: number;
  name: string;
  phone?: string | null;
  message_template?: string | null;
  on_morning_run?: boolean;
}

export interface OrderGroup<T extends OrderItem = OrderItem> {
  /** null = Unassigned. */
  vendor: OrderVendor | null;
  /** Ordered every day, low or not. */
  daily: T[];
  /** Below the alert level, and not already in daily. */
  low: T[];
  /** Everything else they sell. */
  more: T[];
}

export const isDaily = (item: Pick<OrderItem, 'daily_qty' | 'daily_marys_qty'>) =>
  Number(item.daily_qty ?? 0) + Number(item.daily_marys_qty ?? 0) > 0;

/** Units bought by the hundred rather than one at a time. */
const SMALL_UNITS = new Set(['g', 'ml']);

/**
 * Enough to get back to twice the alert level, rounded up to something a
 * vendor would sell: whole units, or hundreds of g/ml. A yes/no item has no
 * quantity, just a name.
 */
export function suggestQuantity(item: Pick<OrderItem, 'unit' | 'current_quantity' | 'min_threshold' | 'count_mode'>): number | null {
  if (item.count_mode === 'presence') return null;
  const threshold = Number(item.min_threshold);
  const short = 2 * threshold - Number(item.current_quantity);
  const step = SMALL_UNITS.has(item.unit.trim().toLowerCase()) ? 100 : 1;
  const rounded = Math.ceil(short / step) * step;
  return rounded > 0 ? rounded : step;
}

/**
 * What to order for Lily before anyone changes it: the everyday amount, or what
 * brings a low item back up, whichever is more. null = nothing suggested.
 */
export function startQuantity(item: OrderItem): number | null {
  const most = Math.max(Number(item.daily_qty ?? 0), item.is_low_stock ? suggestQuantity(item) ?? 0 : 0);
  return most > 0 ? most : null;
}

/**
 * Active items by default vendor. Vendors with something due come first, then
 * by name; Unassigned is last, and only there when something in it is due.
 */
export function groupOrders<T extends OrderItem>(items: T[], vendors: OrderVendor[]): OrderGroup<T>[] {
  const groups = new Map<number | null, OrderGroup<T>>(
    [...vendors, null].map(vendor => [vendor?.id ?? null, { vendor, daily: [], low: [], more: [] }]),
  );
  for (const item of items) {
    if (!item.is_active) continue;
    const group = groups.get(item.default_vendor_id ?? null) ?? groups.get(null)!;
    group[isDaily(item) ? 'daily' : item.is_low_stock ? 'low' : 'more'].push(item);
  }
  const due = (group: OrderGroup<T>) => group.daily.length + group.low.length > 0;
  return [...groups.values()]
    .filter(group => due(group) || (group.vendor && group.more.length > 0))
    .sort((a, b) =>
      Number(a.vendor === null) - Number(b.vendor === null)
      || Number(due(b)) - Number(due(a))
      || (a.vendor?.name ?? '').localeCompare(b.vendor?.name ?? ''));
}

/** Vendors set to "Morning run" (vendors.on_morning_run) first, the rest after; each keeps groupOrders' order. */
export function splitMorningRun<T extends OrderItem>(groups: OrderGroup<T>[]) {
  return {
    morning: groups.filter(group => group.vendor?.on_morning_run),
    others: groups.filter(group => !group.vendor?.on_morning_run),
  };
}

/** "Good evening" at the end of the night's count, whatever time it is. */
export function greeting(hour: number): string {
  if (hour >= 4 && hour < 12) return 'Good morning';
  if (hour >= 12 && hour < 17) return 'Good afternoon';
  return 'Good evening';
}

// Abbreviations read the same for any amount: 1 kg, 5 kg, 40 pcs.
const ABBREVIATIONS = new Set(['g', 'kg', 'ml', 'l', 'pcs', 'pc', 'nos', 'no', 'pkt', 'pkts']);

/** The unit as a vendor reads it: 3 bottles, 1 bottle, 6 portions, 2 boxes, 5 kg. */
export function unitFor(unit: string, quantity: number): string {
  const word = unit.trim();
  if (quantity === 1 || ABBREVIATIONS.has(word.toLowerCase()) || /s$/i.test(word)) return word;
  return /(x|ch|sh)$/i.test(word) ? `${word}es` : `${word}s`;
}

/** A quantity as a person writes it: 5, 1.5, 500. */
const showNumber = (value: number) => String(Math.round(value * 1000) / 1000);

export interface OrderLine {
  name: string;
  unit: string;
  /** null = no quantity (a yes/no item, or the owner cleared it): the name alone. */
  quantity: number | null;
}

const SMALLER: Record<string, string> = { kg: 'g', l: 'ml' };

/** An amount as a vendor says it: 5 kg, 3 bottles, and 250 g rather than 0.25 kg. */
export function showAmount(quantity: number, unit: string): string {
  const smaller = SMALLER[unit.trim().toLowerCase()];
  return smaller && quantity > 0 && quantity < 1
    ? `${showNumber(quantity * 1000)} ${smaller}`
    : `${showNumber(quantity)} ${unitFor(unit, quantity)}`;
}

/** One order line, the same for every vendor: "• Onion — 5 kg", or the name alone. */
export function orderLine(line: OrderLine): string {
  return line.quantity == null ? `• ${line.name}` : `• ${line.name} — ${showAmount(line.quantity, line.unit)}`;
}

/** Today's message, used when a vendor has no template of their own. */
export const DEFAULT_TEMPLATE = '{greeting}. Please send tomorrow:\n{items}';

/** The words a template can use; anything else in braces is left as typed. */
export const PLACEHOLDERS = ['{vendor}', '{date}', '{items}', '{greeting}'] as const;

/** The date as a vendor reads it: 7 Dec 2026 (the device's local day, not UTC). */
export function orderDate(date: Date): string {
  return date.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
}

/** A vendor's template filled in. Blank = DEFAULT_TEMPLATE. Every copy of a placeholder is replaced. */
export function expandTemplate(
  template: string | null | undefined,
  { vendor, date, lines }: { vendor: string; date: Date; lines: OrderLine[] },
): string {
  const values: Record<string, string> = {
    '{vendor}': vendor,
    '{date}': orderDate(date),
    '{items}': lines.map(orderLine).join('\n'),
    '{greeting}': greeting(date.getHours()),
  };
  const text = template?.trim() ? template : DEFAULT_TEMPLATE;
  return text.replace(/\{(vendor|date|items|greeting)\}/g, match => values[match]);
}

/** The default message as it is pasted into WhatsApp or Telegram. */
export function renderMessage(lines: OrderLine[], hour: number): string {
  const at = new Date();
  at.setHours(hour);
  return expandTemplate(null, { vendor: '', date: at, lines });
}

/** A quantity as typed into the order: a positive number, or null when blank. */
export function parseOrderQuantity(text: string): number | null {
  const cleaned = text.trim().replace(/,/g, '.');
  if (!/^\d*\.?\d+$/.test(cleaned)) return null;
  const value = Number(cleaned);
  return value > 0 ? value : null;
}
