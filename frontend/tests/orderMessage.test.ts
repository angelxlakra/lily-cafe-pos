// Run with: npm test
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { expandTemplate, greeting, groupOrders, parseOrderQuantity, splitMorningRun, renderMessage, showAmount, startQuantity, suggestQuantity, unitFor } from '../src/utils/orderMessage.ts';

const item = (over: Record<string, unknown>) => ({
  id: 1, name: 'Chicken boneless', unit: 'kg', current_quantity: '1', min_threshold: '3',
  count_mode: 'number' as const, is_active: true, is_low_stock: true, default_vendor_id: null, ...over,
});

test('a suggestion gets back to twice the alert level, in amounts a vendor sells', () => {
  // Alert at 3 kg, 1 kg left: 5 kg brings it to 6.
  assert.equal(suggestQuantity(item({})), 5);
  assert.equal(suggestQuantity(item({ current_quantity: '1.5' })), 5); // 4.5 rounds up
  // Grams are bought by the hundred.
  assert.equal(suggestQuantity(item({ unit: 'g', current_quantity: '120', min_threshold: '250' })), 400);
  // A yes/no item is asked for by name alone.
  assert.equal(suggestQuantity(item({ count_mode: 'presence', unit: 'yes/no' })), null);
});

test('each vendor lists everyday items, then low ones, then the rest', () => {
  const vendors = [{ id: 7, name: 'Raju Chicken Centre' }, { id: 3, name: 'Lakshmi Dairy' }, { id: 1, name: 'A Packaging' }, { id: 2, name: 'Sells nothing yet' }];
  const groups = groupOrders([
    item({ id: 1, name: 'Chicken boneless', default_vendor_id: 7 }),
    item({ id: 2, name: 'Paneer', default_vendor_id: 3 }),
    item({ id: 3, name: 'Garbage bags' }),
    item({ id: 4, name: 'Milk', default_vendor_id: 3, daily_qty: '5.00' }), // low as well: listed once
    item({ id: 5, name: 'Curd', is_low_stock: false, default_vendor_id: 3, daily_marys_qty: '1.00' }),
    item({ id: 6, name: 'Butter', is_low_stock: false, default_vendor_id: 3 }),
    item({ id: 7, name: 'Retired', is_active: false }),
    item({ id: 8, name: 'Vendor since deleted', default_vendor_id: 99 }),
    item({ id: 9, name: 'Cups', is_low_stock: false, default_vendor_id: 1 }),
  ], vendors);

  // Nothing due from A Packaging, so it comes after the vendors with something to order.
  assert.deepEqual(groups.map(g => g.vendor?.name ?? 'Unassigned'), ['Lakshmi Dairy', 'Raju Chicken Centre', 'A Packaging', 'Unassigned']);
  const names = (list: { name: string }[]) => list.map(i => i.name);
  assert.deepEqual(names(groups[0].daily), ['Milk', 'Curd']);
  assert.deepEqual(names(groups[0].low), ['Paneer']);
  assert.deepEqual(names(groups[0].more), ['Butter']);
  assert.deepEqual(names(groups[3].low), ['Garbage bags', 'Vendor since deleted']);
});

test('an item with no vendor and nothing due makes no Unassigned card', () => {
  assert.deepEqual(groupOrders([item({ is_low_stock: false })], []), []);
});

test('an everyday item starts at its amount, or more when it has also run low', () => {
  assert.equal(startQuantity(item({ is_low_stock: false, daily_qty: '0.25' })), 0.25);
  assert.equal(startQuantity(item({ daily_qty: '0.25' })), 5);
  assert.equal(startQuantity(item({ daily_qty: '8' })), 8);
  assert.equal(startQuantity(item({ is_low_stock: false })), null);
});

test('part of a kilo or litre is said in grams or ml', () => {
  assert.equal(showAmount(0.25, 'kg'), '250 g');
  assert.equal(showAmount(0.5, 'L'), '500 ml');
  assert.equal(showAmount(1.5, 'kg'), '1.5 kg');
  assert.equal(showAmount(0.5, 'bottle'), '0.5 bottles');
});

test('the message reads like the owner wrote it', () => {
  assert.equal(
    renderMessage([
      { name: 'Chicken boneless', unit: 'kg', quantity: 5 },
      { name: 'Paneer', unit: 'kg', quantity: 1.5 },
      { name: 'Coriander', unit: 'yes/no', quantity: null },
    ], 22),
    'Good evening. Please send tomorrow:\n• Chicken boneless — 5 kg\n• Paneer — 1.5 kg\n• Coriander',
  );
  assert.equal(greeting(9), 'Good morning');
  assert.equal(greeting(14), 'Good afternoon');
  assert.equal(greeting(1), 'Good evening'); // a count that runs past midnight
});

test('units read the way a vendor says them', () => {
  assert.equal(unitFor('bottle', 3), 'bottles');
  assert.equal(unitFor('bottle', 1), 'bottle');
  assert.equal(unitFor('portion', 6), 'portions');
  assert.equal(unitFor('box', 2), 'boxes');
  assert.equal(unitFor('kg', 5), 'kg');
  assert.equal(unitFor('L', 2), 'L');
  assert.equal(unitFor('pcs', 40), 'pcs');
  assert.equal(
    renderMessage([{ name: 'Hot sauce', unit: 'bottle', quantity: 3 }], 22),
    'Good evening. Please send tomorrow:\n• Hot sauce — 3 bottles',
  );
});

test('quantities read the way people type them', () => {
  assert.equal(parseOrderQuantity('5'), 5);
  assert.equal(parseOrderQuantity('1,5'), 1.5);
  assert.equal(parseOrderQuantity(''), null);
  assert.equal(parseOrderQuantity('0'), null);
});

test("a vendor's own template fills in every placeholder, every time it appears", () => {
  const lines = [
    { name: 'Onion', unit: 'kg', quantity: 5 },
    { name: 'Coriander', unit: 'yes/no', quantity: null },
  ];
  const date = new Date(2026, 11, 7, 22, 0); // 7 Dec 2026, 10 pm local
  assert.equal(
    expandTemplate('Hi {vendor}, order for {date}:\n{items}\nThanks {vendor}! {unknown}', { vendor: 'Raju', date, lines }),
    'Hi Raju, order for 7 Dec 2026:\n• Onion — 5 kg\n• Coriander\nThanks Raju! {unknown}',
  );
  // No template (or a blank one) is exactly today's message.
  for (const blank of [null, '', '   ']) {
    assert.equal(expandTemplate(blank, { vendor: 'Raju', date, lines }), renderMessage(lines, 22));
  }
  assert.equal(expandTemplate('{greeting}! {items}', { vendor: '', date, lines: [] }), 'Good evening! ');
});

test('morning run vendors are picked out by their setting, not their name', () => {
  const vendors = [
    { id: 1, name: 'Sabji market', on_morning_run: true },
    { id: 2, name: 'Lakshmi Dairy' },
    { id: 3, name: 'Chicken shop', on_morning_run: true },
  ];
  const groups = groupOrders([
    item({ id: 1, default_vendor_id: 1 }), item({ id: 2, default_vendor_id: 2 }),
    item({ id: 3, default_vendor_id: 3 }), item({ id: 4 }),
  ], vendors);
  const { morning, others } = splitMorningRun(groups);
  assert.deepEqual(morning.map(g => g.vendor?.name), ['Chicken shop', 'Sabji market']);
  assert.deepEqual(others.map(g => g.vendor?.name ?? 'Unassigned'), ['Lakshmi Dairy', 'Unassigned']);
});
