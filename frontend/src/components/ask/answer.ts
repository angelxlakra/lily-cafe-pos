// The Ask page's own logic, apart from React so it can be tested on its own.
// Nothing here works out a sales figure: those all arrive from the backend.

import type { AskRequest, AskResponse, Change, PeriodOut, Plan, PlanBlock, Scope, Unit } from '../../api/ask';

export type Page = { title: string; response: AskResponse; scrollY: number };

// ----------------------------------------------------------------------
// Words
// ----------------------------------------------------------------------

/** Under 5% is "about the same", as in the backend's own sentences. */
export function changeWord(change: number | null, pct: number | null): string {
  if (pct === null) return change !== null && change < 0 ? 'none now' : 'no earlier sales';
  if (Math.abs(pct) < 5) return 'about the same';
  return `${pct < 0 ? 'down' : 'up'} ${Math.round(Math.abs(pct))}%`;
}

/** "Down 11% on the week before" */
export function changeLine(change: number | null, pct: number | null, than: string): string {
  const word = changeWord(change, pct);
  const said = word[0].toUpperCase() + word.slice(1);
  if (pct === null) return change !== null && change < 0 ? said : `${said} to compare with`;
  return `${said} ${Math.abs(pct) < 5 ? 'as' : 'on'} ${than}`;
}

/** "₹4.2k": for bars, where the full amount doesn't fit. */
export function shortAmount(value: number, unit: Unit): string {
  const sign = unit === 'rupees' ? '₹' : '';
  const cut = (n: number) => String(n < 9.95 ? Math.round(n * 10) / 10 : Math.round(n));
  if (value >= 99500) return `${sign}${cut(value / 100000)}L`;
  if (value >= 1000) return `${sign}${cut(value / 1000)}k`;
  return `${sign}${Math.round(value)}`;
}

/** What the backend compares with by default: the same weekdays for a day or a week, else the days just before. */
export function beforeWord(bucket: string, points: { date: string | null }[]): string {
  if (bucket === 'part') return 'Week earlier';
  const fromMonday = new Date(`${points[0]?.date}T00:00`).getDay() === 1;
  return fromMonday || points.length === 7 ? 'Week before' : 'Days before';
}

// ----------------------------------------------------------------------
// Plans
// ----------------------------------------------------------------------

const EMPTY: PlanBlock = {
  type: 'trend', report: null, dish: null, limit: null, measure: null, measures: null, scope: null,
  period: null, compare_to: null, side_a: null, side_b: null, by: null, order: null,
};

export const ALL: Scope = { kind: 'all', name: null };

export function makePlan(...blocks: Partial<PlanBlock>[]): Plan {
  return { action: 'answer', blocks: blocks.map((b) => ({ ...EMPTY, ...b })), message: null, closest: [] };
}

export function salesPlan(scope: Scope, period: PeriodOut | null): Plan {
  const allTime = period?.kind === 'named' && period.name === 'all_time';
  return makePlan({ type: 'trend', measure: 'sales', scope, period, compare_to: allTime ? null : { kind: 'previous' } });
}

export function comparePlan(a: Scope, b: Scope, period: PeriodOut | null): Plan {
  return makePlan({ type: 'compare', side_a: { scope: a, period }, side_b: { scope: b, period } });
}

export function buildRequest(
  input: { question: string } | { plan: Plan; change?: Change },
  open: Page | null,
): AskRequest {
  if ('plan' in input) return { ...input, blocks: true };
  return {
    question: input.question,
    previous: open?.response.plan ?? null,
    previous_question: open?.title ?? null,
    blocks: true,
  };
}

/** An older server answers with a single report: the same page, with one block. */
export function asAnswer(response: AskResponse): AskResponse {
  const old = response as unknown as Record<string, never>;
  const lists = { candidates: response.candidates ?? [], suggestions: response.suggestions ?? [] };
  if (old.kind !== 'report') return { ...response, plan: response.plan ?? old.decision ?? null, ...lists };
  const { report_id, title, period_label, dish, caption, data } = old;
  return {
    kind: 'answer', title, headline: null, controls: null, plan: old.decision, message: null, ...lists,
    blocks: [{ type: 'report', title, period_label, compare_label: null, report_id, dish, caption, data, error: null }],
  };
}

// ----------------------------------------------------------------------
// Pages
// ----------------------------------------------------------------------

/** A tap or a question. */
export const openPage = (stack: Page[], page: Page): Page[] => [...stack, page];

/** A control. */
export const replacePage = (stack: Page[], page: Page): Page[] => [...stack.slice(0, -1), page];

export const addRecent = (recent: Page[], page: Page): Page[] =>
  [page, ...recent.filter((p) => p.title !== page.title)].slice(0, 8);
