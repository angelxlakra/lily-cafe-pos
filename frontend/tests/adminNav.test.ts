// Run with: npm test (needs Node 22.6+)
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { activeGroupId, navFor } from '../src/utils/adminNav.ts';

const labels = (isOwner: boolean, branch: 'lily' | 'mk') =>
  navFor(isOwner, branch).map(g => `${g.label}: ${g.pages.map(p => p.label).join(', ')}`);
const bar = (isOwner: boolean, branch: 'lily' | 'mk') =>
  navFor(isOwner, branch).flatMap(g => g.pages).flatMap(p => p.bar ?? []);

test('the owner on Lily sees everything but Daily sales', () => {
  assert.deepEqual(labels(true, 'lily'), [
    'Every day: Order history, Active orders, Cash counter, Attendance, Morning run, Daily sheet, Inventory count',
    'Stock: Inventory, Vendor orders, Transfers, Stock log, Waste log',
    'Tables: Tables',
    'Staff management: Staff list, Pay',
    'Menu and recipes: Menu, Recipes',
    'Reports and setup: Analytics, Vendors, Items and categories, Cafe settings',
  ]);
});

test("the owner on Mary's sees no orders, menu, analytics, cafe settings or vendors", () => {
  assert.deepEqual(labels(true, 'mk'), [
    'Every day: Daily sales, Cash counter, Attendance, Morning run, Daily sheet, Inventory count',
    'Stock: Inventory, Transfers, Stock log, Waste log',
    'Staff management: Staff list, Pay',
    'Menu and recipes: Recipes',
    'Reports and setup: Items and categories',
  ]);
});

test('admins see no owner pages, Vendor orders included', () => {
  assert.deepEqual(labels(false, 'lily'), [
    'Every day: Order history, Active orders, Cash counter, Attendance, Morning run, Daily sheet, Inventory count',
    'Stock: Inventory, Transfers, Stock log, Waste log',
    'Tables: Tables',
    'Menu and recipes: Menu',
  ]);
  assert.deepEqual(labels(false, 'mk'), [
    'Every day: Daily sales, Cash counter, Attendance, Morning run, Daily sheet, Inventory count',
    'Stock: Inventory, Transfers, Stock log, Waste log',
  ]);
});

test('the phone bar holds the four daily jobs of the branch', () => {
  assert.deepEqual(bar(false, 'lily'), ['Orders', 'Cash', 'Attendance', 'Count']);
  assert.deepEqual(bar(true, 'mk'), ['Sales', 'Cash', 'Attendance', 'Count']);
});

test('a page inside another lights up its parent group', () => {
  const nav = navFor(true, 'lily');
  assert.equal(activeGroupId(nav, '/admin/ops/recipes/dish/4'), 'menu');
  assert.equal(activeGroupId(nav, '/admin/ops/attendance/staff/2'), 'daily');
  assert.equal(activeGroupId(nav, '/admin/ops/staff'), 'staff');
  assert.equal(activeGroupId(nav, '/admin/cash-day'), null);
});
