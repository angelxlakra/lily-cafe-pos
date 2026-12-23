// What a setup grid cell means and what's wrong with it. Pure, tested in tests/setupCells.test.ts.

import { parseQty } from '../utils/countQuantity.ts';
import { parseTyped } from './packPrice.ts';

export type Field =
  | 'category_id' | 'name' | 'brand' | 'count_mode' | 'current_quantity' | 'unit'
  | 'pack_size' | 'pack_unit' | 'min_threshold' | 'cost_per_unit' | 'default_vendor_id';
export type Cells = Record<Field, string>;

export const NUMERIC = new Set<Field>(['current_quantity', 'pack_size', 'min_threshold']);
// A yes/no item has none of these; the server sets them.
const NOT_FOR_PRESENCE = new Set<Field>(['unit', 'pack_size', 'pack_unit', 'min_threshold', 'cost_per_unit']);

/** Compare what a cell means, so "46" and "46.0" aren't a change. */
function norm(field: Field, value: string): string {
  const text = value.trim();
  if (NUMERIC.has(field) && text !== '') return String(parseQty(text) ?? text);
  if (field === 'cost_per_unit' && text !== '') {
    // Unit-free on purpose: a bare price left alone through a g -> kg change isn't an edit.
    const pack = parseTyped(text, '');
    return pack ? `${pack.price}/${pack.quantity}${pack.unit.toLowerCase()}` : text;
  }
  return text;
}

export const isDirty = (field: Field, original: Cells, cells: Cells) => norm(field, original[field]) !== norm(field, cells[field]);
export const applies = (field: Field, cells: Cells) => cells.count_mode !== 'presence' || !NOT_FOR_PRESENCE.has(field);

function cellError(field: Field, cells: Cells): string | null {
  if (!applies(field, cells)) return null;
  const text = cells[field].trim();
  if (field === 'name' || field === 'unit') return text ? null : 'Required';
  if (field === 'brand' && text.length > 100) return 'Too long';
  if (field === 'pack_unit' && !text && cells.pack_size.trim()) return 'Needs a unit';
  if (field === 'pack_size' && !text && cells.pack_unit.trim()) return 'Needs a size';
  if (field === 'cost_per_unit') return !text || text === '0' || parseTyped(text, cells.unit.trim()) ? null : 'Like 58, or 58 / 400 g';
  if (!NUMERIC.has(field)) return null;
  if (text === '') return field === 'current_quantity' || field === 'min_threshold' ? 'Required' : null;
  const value = parseQty(text);
  if (value === null) return 'Not a number';
  if (value < 0) return "Can't be below 0";
  if (field === 'pack_size' && value === 0) return 'Must be above 0';
  return null;
}

/**
 * An error this edit made. What was already in the list when it loaded doesn't count: stock can go
 * below zero (a batch or the morning run used more than was counted), and that must not lock every other row.
 */
export function blockingError(field: Field, original: Cells, cells: Cells): string | null {
  const error = cellError(field, cells);
  return error && (isDirty(field, original, cells) || !cellError(field, original)) ? error : null;
}
