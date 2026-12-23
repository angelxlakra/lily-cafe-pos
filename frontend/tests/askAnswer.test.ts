import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  addRecent,
  asAnswer,
  beforeWord,
  buildRequest,
  changeLine,
  changeWord,
  comparePlan,
  openPage,
  replacePage,
  salesPlan,
  shortAmount,
  type Page,
} from '../src/components/ask/answer.ts';

const DAY = { kind: 'day', date: '2026-12-22' } as const;
const CHAI = { kind: 'dish', name: 'Masala Chai' } as const;
const COFFEE = { kind: 'dish', name: 'Filter Coffee' } as const;

const page = (title: string): Page => ({
  title,
  response: asAnswer({ kind: 'answer', title, plan: salesPlan(CHAI, DAY) } as never),
  scrollY: 0,
});

test('a change reads as a full line', () => {
  assert.equal(changeLine(-9, -11.25, 'the week before'), 'Down 11% on the week before');
  assert.equal(changeLine(1, 2, 'the week before'), 'About the same as the week before');
  assert.equal(changeLine(5, null, 'the week before'), 'No earlier sales to compare with');
  assert.equal(changeLine(-5, null, 'the week before'), 'None now');
});

test('a change is said in words, and under 5% is about the same', () => {
  assert.equal(changeWord(-9, -11.25), 'down 11%');
  assert.equal(changeWord(9, 11.25), 'up 11%');
  assert.equal(changeWord(-2, -3), 'about the same');
  assert.equal(changeWord(5, null), 'no earlier sales');
  assert.equal(changeWord(null, null), 'no earlier sales');
  // Down to nothing has no percentage, but it is a fall, not a missing past.
  assert.equal(changeWord(-9, null), 'none now');
});

test('a tap or change sends the plan and no question', () => {
  const plan = salesPlan(CHAI, DAY);
  const change = { measure: 'quantity' } as const;
  assert.deepEqual(buildRequest({ plan }, page('Chai')), { plan, blocks: true });
  assert.deepEqual(buildRequest({ plan, change }, null), { plan, change, blocks: true });
});

test('a question carries the open page, so "and last month?" works', () => {
  const open = page('Masala Chai, yesterday');
  assert.deepEqual(buildRequest({ question: 'and last month?' }, open), {
    question: 'and last month?',
    previous: open.response.plan,
    previous_question: 'Masala Chai, yesterday',
    blocks: true,
  });
  assert.deepEqual(buildRequest({ question: 'sales' }, null), {
    question: 'sales',
    previous: null,
    previous_question: null,
    blocks: true,
  });
});

test('opening adds a page, a change replaces it', () => {
  const stack = [page('a'), page('b')];
  assert.deepEqual(openPage(stack, page('c')).map((p) => p.title), ['a', 'b', 'c']);
  assert.deepEqual(replacePage(stack, page('c')).map((p) => p.title), ['a', 'c']);
  assert.equal(stack.length, 2);
});

test('recent is newest first, one per title, at most 8', () => {
  const eight = Array.from({ length: 8 }, (_, i) => page(String(i)));
  assert.deepEqual(addRecent(eight, page('3')).map((p) => p.title), ['3', '0', '1', '2', '4', '5', '6', '7']);
  assert.deepEqual(addRecent(eight, page('new')).map((p) => p.title), ['new', '0', '1', '2', '3', '4', '5', '6']);
});

test('comparing with another dish keeps the days of the open page', () => {
  const plan = comparePlan(CHAI, COFFEE, DAY);
  assert.deepEqual(plan.blocks[0].side_a, { scope: CHAI, period: DAY });
  assert.deepEqual(plan.blocks[0].side_b, { scope: COFFEE, period: DAY });
  // The server rejects a block with fields missing or stray.
  assert.equal(Object.keys(plan.blocks[0]).length, 13);
  assert.equal(plan.blocks[0].period, null);
});

test('all time has nothing before it', () => {
  assert.deepEqual(salesPlan(CHAI, DAY).blocks[0].compare_to, { kind: 'previous' });
  assert.equal(salesPlan(CHAI, { kind: 'named', name: 'all_time' }).blocks[0].compare_to, null);
});

test('an older server\'s single report becomes a page with one block', () => {
  const decision = { action: 'report' };
  const answer = asAnswer({
    kind: 'report', report_id: 'gst', title: 'GST collected', period_label: 'November 2026',
    dish: null, caption: 'GST was ₹5.', data: { a: 1 }, message: null, candidates: [], decision,
  } as never);
  assert.equal(answer.kind, 'answer');
  assert.equal(answer.blocks?.[0].report_id, 'gst');
  assert.equal(answer.blocks?.[0].caption, 'GST was ₹5.');
  assert.equal(answer.plan, decision);
  assert.deepEqual(answer.suggestions, []);
});

test('bar labels stay short', () => {
  assert.equal(shortAmount(940, 'rupees'), '₹940');
  assert.equal(shortAmount(4230, 'rupees'), '₹4.2k');
  assert.equal(shortAmount(9960, 'rupees'), '₹10k');
  assert.equal(shortAmount(42300, 'rupees'), '₹42k');
  assert.equal(shortAmount(99600, 'rupees'), '₹1L');
  assert.equal(shortAmount(142300, 'rupees'), '₹1.4L');
  assert.equal(shortAmount(1240, 'count'), '1.2k');
});

test('the comparison toggle names what the server compares with', () => {
  const on = (...dates: string[]) => dates.map((date) => ({ date }));
  assert.equal(beforeWord('part', on('2026-12-22')), 'Week earlier');
  assert.equal(beforeWord('day', on('2026-12-21', '2026-12-22')), 'Week before'); // Monday so far
  assert.equal(beforeWord('day', on('2026-12-15', '', '', '', '', '', '2026-12-21')), 'Week before');
  assert.equal(beforeWord('day', on('2026-12-15', '2026-12-16', '2026-12-17')), 'Days before');
});
