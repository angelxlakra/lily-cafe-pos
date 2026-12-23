import assert from 'node:assert/strict';
import { test } from 'node:test';
import { blockingError, type Cells } from '../src/ops/setupCells.ts';

const rice: Cells = {
  category_id: '1', name: 'Rice', brand: '', count_mode: 'number', current_quantity: '25', unit: 'kg',
  pack_size: '', pack_unit: '', min_threshold: '10', cost_per_unit: '', default_vendor_id: '',
};
const blocked = (original: Cells, edit: Partial<Cells>) => {
  const cells = { ...original, ...edit };
  return (Object.keys(cells) as (keyof Cells)[]).filter(field => blockingError(field, original, cells));
};

test('stock already below zero never blocks Save', () => {
  const below = { ...rice, current_quantity: '-974' };
  assert.deepEqual(blocked(below, {}), []);
  assert.deepEqual(blocked(below, { min_threshold: '5' }), []);
  assert.deepEqual(blocked(below, { current_quantity: '4' }), []);
});

test('a bad value typed here does block', () => {
  assert.deepEqual(blocked(rice, { current_quantity: '-3' }), ['current_quantity']);
  assert.equal(blockingError('current_quantity', rice, { ...rice, current_quantity: '-3' }), "Can't be below 0");
  assert.deepEqual(blocked(rice, { min_threshold: 'lots' }), ['min_threshold']);
  assert.deepEqual(blocked(rice, { name: ' ' }), ['name']);
  assert.deepEqual(blocked({ ...rice, current_quantity: '-974' }, { current_quantity: '-5' }), ['current_quantity']);
});

test('an untouched cell blocks when an edit beside it makes it wrong', () => {
  assert.deepEqual(blocked(rice, { pack_size: '500' }), ['pack_unit']);
});
