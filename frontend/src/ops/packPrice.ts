// "₹99 / 10 g": a price and the pack it buys, as the owners write it. Pure, tested in tests/packPrice.test.ts.

export interface PackPrice {
  price: number;
  quantity: number;
  unit: string;
}

const FORM = /^\s*(?:₹|rs\.?)?\s*([\d,]+(?:\.\d+)?)\s*\/\s*(\d+(?:\.\d+)?)?\s*([a-zA-Z]+)\s*$/i;

/** "₹99 / 10 g", "99/10g", "75 / kg" (one kg). Anything else is null. */
export function parsePackPrice(text: string): PackPrice | null {
  const match = FORM.exec(text);
  if (!match) return null;
  const price = Number(match[1].replace(/,/g, ''));
  const quantity = match[2] === undefined ? 1 : Number(match[2]);
  if (!(price > 0) || !(quantity > 0)) return null;
  return { price, quantity, unit: match[3].toLowerCase() };
}

const number = (value: number) => value.toLocaleString('en-IN', { maximumFractionDigits: 4 });

/** The same form back: "₹99 / 10 g", or "₹40 / kg" for one. */
export function formatPackPrice(price: number, packQuantity: number, packUnit: string): string {
  const pack = packQuantity === 1 ? packUnit : `${number(packQuantity)} ${packUnit}`;
  return `₹${number(price)} / ${pack}`;
}

const MEASURE: Record<string, { per: string; factor: number }> = {
  g: { per: 'kg', factor: 0.001 }, kg: { per: 'kg', factor: 1 },
  ml: { per: 'L', factor: 0.001 }, l: { per: 'L', factor: 1 },
};

/** The rate a pack works out to, per kg, L or one piece: "₹58 / 400 g" → "₹145 / kg". */
export function normalizedRate(pack: PackPrice): string {
  const measure = MEASURE[pack.unit.toLowerCase()];
  const per = measure ? measure.per : ['pcs', 'pc'].includes(pack.unit.toLowerCase()) ? 'pc' : pack.unit;
  const rate = Math.round((pack.price / (pack.quantity * (measure ? measure.factor : 1))) * 100) / 100;
  // Money with paise shows both digits: ₹162.50, not ₹162.5.
  const digits = Number.isInteger(rate) ? 0 : 2;
  return `₹${rate.toLocaleString('en-IN', { minimumFractionDigits: digits, maximumFractionDigits: digits })} / ${per}`;
}

type Num = number | string;
interface StoredPack { price: Num; pack_quantity: Num; pack_unit: string }
const fromStored = (p: StoredPack): PackPrice => ({ price: Number(p.price), quantity: Number(p.pack_quantity), unit: p.pack_unit });

/** A price to show: as typed (or billed) and, when it reads differently, its normalized rate. */
export interface ShownPrice { typed: string; rate: string | null }

export function showPack(pack: PackPrice, suffix = ''): ShownPrice {
  const typed = formatPackPrice(pack.price, pack.quantity, pack.unit) + suffix;
  const rate = normalizedRate(pack);
  return { typed, rate: rate === typed ? null : rate };
}

/** An item's price everywhere it shows: the purchase as billed, else the price as typed. */
export function itemPrice(item: {
  unit: string; current_price?: Num | null; price_source?: string | null;
  price_bill?: { total: Num; quantity: Num; unit: string; pack_count?: Num | null } | null;
  typed_price?: StoredPack | null;
}): ShownPrice | null {
  if (item.current_price == null) return null;
  const bill = item.price_source === 'purchase' ? item.price_bill : null;
  if (bill) {
    const packs = bill.pack_count != null && Number(bill.pack_count) > 1 ? ` · ${Number(bill.pack_count)} packs` : '';
    return showPack({ price: Number(bill.total), quantity: Number(bill.quantity), unit: bill.unit }, packs);
  }
  if (item.typed_price) return showPack(fromStored(item.typed_price));
  return showPack({ price: Number(item.current_price), quantity: 1, unit: item.unit });
}

/** The MRP as typed, with its rate; null when none is set. */
export function itemMrp(item: { mrp?: StoredPack | null }): ShownPrice | null {
  return item.mrp ? showPack(fromStored(item.mrp)) : null;
}

/** What goes in an edit box: "58 / 400 g", or "58" for a price per the item's own unit. */
export function editText(pack: StoredPack | null | undefined, itemUnit: string): string {
  if (!pack) return '';
  const p = fromStored(pack);
  const price = String(p.price);
  if (p.quantity === 1 && p.unit.toLowerCase() === itemUnit.toLowerCase()) return price;
  return `${price} / ${p.quantity === 1 ? '' : `${p.quantity} `}${p.unit}`;
}

/** A typed price box: a bare number is per the item's own unit; otherwise the pack form. */
export function parseTyped(text: string, itemUnit: string): PackPrice | null {
  const bare = /^\s*(?:₹|rs\.?)?\s*([\d,]*\.?\d+)\s*$/i.exec(text);
  if (bare) {
    const price = Number(bare[1].replace(/,/g, ''));
    return price > 0 ? { price, quantity: 1, unit: itemUnit } : null;
  }
  return parsePackPrice(text);
}
