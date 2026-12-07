import { test } from 'node:test';
import assert from 'node:assert/strict';
import { salesMaths } from '../src/utils/sales.ts';

test('total is cash + UPI + card, average is total ÷ orders', () => {
  assert.deepEqual(salesMaths(40, 3000.5, 4500, 499.5), { total: 8000, average: 200 });
  assert.deepEqual(salesMaths(3, 100, 0, 0), { total: 100, average: 33.33 });
});

test('no orders means no average', () => {
  assert.deepEqual(salesMaths(0, 0, 0, 0), { total: 0, average: null });
});
