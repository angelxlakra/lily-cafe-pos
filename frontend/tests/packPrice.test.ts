// Run with: npm test
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { formatPackPrice, parsePackPrice } from '../src/ops/packPrice.ts';

test('parsePackPrice reads the forms the owners type', () => {
  assert.deepEqual(parsePackPrice('₹99 / 10 g'), { price: 99, quantity: 10, unit: 'g' });
  assert.deepEqual(parsePackPrice('99/10g'), { price: 99, quantity: 10, unit: 'g' });
  assert.deepEqual(parsePackPrice('60 / 250 g'), { price: 60, quantity: 250, unit: 'g' });
  assert.deepEqual(parsePackPrice('439/500ml'), { price: 439, quantity: 500, unit: 'ml' });
  assert.deepEqual(parsePackPrice('75 / kg'), { price: 75, quantity: 1, unit: 'kg' });
  assert.deepEqual(parsePackPrice('₹35/500 g'), { price: 35, quantity: 500, unit: 'g' });
  assert.deepEqual(parsePackPrice('₹1,541 / kg'), { price: 1541, quantity: 1, unit: 'kg' });
});

test('parsePackPrice refuses anything else', () => {
  assert.equal(parsePackPrice('abc'), null);
  assert.equal(parsePackPrice('99'), null);
  assert.equal(parsePackPrice(''), null);
  assert.equal(parsePackPrice('99 / 0 g'), null);
  assert.equal(parsePackPrice('0 / kg'), null);
});

test('formatPackPrice writes it the way it is typed', () => {
  assert.equal(formatPackPrice(99, 10, 'g'), '₹99 / 10 g');
  assert.equal(formatPackPrice(40, 1, 'kg'), '₹40 / kg');
  assert.equal(formatPackPrice(1541.25, 1, 'kg'), '₹1,541.25 / kg');
  assert.deepEqual(parsePackPrice(formatPackPrice(220, 400, 'g')), { price: 220, quantity: 400, unit: 'g' });
});

test('normalizedRate reads any pack per kg, L or piece', async () => {
  const { normalizedRate, showPack, parseTyped, editText, itemPrice } = await import('../src/ops/packPrice.ts');
  assert.equal(normalizedRate({ price: 58, quantity: 400, unit: 'g' }), '₹145 / kg');
  assert.equal(normalizedRate({ price: 30, quantity: 500, unit: 'ml' }), '₹60 / L');
  assert.equal(normalizedRate({ price: 120, quantity: 10, unit: 'pcs' }), '₹12 / pc');
  assert.equal(normalizedRate({ price: 99, quantity: 7, unit: 'g' }), '₹14,142.86 / kg');
  assert.equal(normalizedRate({ price: 65, quantity: 400, unit: 'g' }), '₹162.50 / kg');
  assert.deepEqual(showPack({ price: 145, quantity: 1, unit: 'kg' }), { typed: '₹145 / kg', rate: null });
  assert.deepEqual(parseTyped('58', 'g'), { price: 58, quantity: 1, unit: 'g' });
  assert.deepEqual(parseTyped('58 / 400 g', 'pcs'), { price: 58, quantity: 400, unit: 'g' });
  assert.equal(parseTyped('0', 'g'), null);
  assert.equal(editText({ price: '58.0000', pack_quantity: '400.0000', pack_unit: 'g' }, 'pcs'), '58 / 400 g');
  assert.equal(editText({ price: '12', pack_quantity: '1', pack_unit: 'kg' }, 'kg'), '12');
  // A purchase shows as billed.
  assert.deepEqual(
    itemPrice({ unit: 'g', current_price: '0.12', price_source: 'purchase', price_bill: { total: '480', quantity: '4', unit: 'kg', pack_count: '2' } }),
    { typed: '₹480 / 4 kg · 2 packs', rate: '₹120 / kg' },
  );
});
