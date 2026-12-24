// The opening page. Made from one ready plan, so opening it never asks the model.
// A part that fails is left out: the owner can still ask.

import { Warning } from '@phosphor-icons/react';
import { useQuery } from '@tanstack/react-query';

import { askQuestion, fetchDigest, type AnswerBlock, type PeriodOut, type Plan } from '../../api/ask';
import { ALL, changeLine, makePlan, salesPlan } from './answer';
import { inr, num } from './format';
import { Row } from './parts';

const named = (name: string): PeriodOut => ({ kind: 'named', name });
const TODAY = salesPlan(ALL, named('today'));
const LAST_WEEK = salesPlan(ALL, named('last_week'));
const HOME = makePlan(
  TODAY.blocks[0],
  { type: 'trend', measure: 'sales', scope: ALL, period: named('last_7_days') },
  LAST_WEEK.blocks[0],
  { type: 'ranking', by: 'dish', order: 'rising', limit: 1, scope: ALL, period: named('this_month'), compare_to: { kind: 'previous' } },
);

export const EXAMPLES = ['Which dishes sold best this month?', 'Are we doing better than last month?', 'When are we busiest?'];

export default function AskHome({
  onOpen, onAsk,
}: {
  onOpen: (title: string, plan: Plan) => void;
  onAsk: (question: string) => void;
}) {
  const sales = useQuery({
    queryKey: ['ask', 'home'],
    queryFn: () => askQuestion({ plan: HOME, blocks: true }),
    staleTime: 60_000,
    retry: false,
  });
  const digest = useQuery({ queryKey: ['ask', 'digest'], queryFn: fetchDigest, staleTime: 60_000, retry: false });

  const [today, week, lastWeek, rising] = sales.data?.blocks ?? [];
  const now = trendOf(today);
  const days = trendOf(week);
  const before = trendOf(lastWeek);
  const riser = rising?.type === 'ranking' ? rising.data?.rows[0] : undefined;
  const warnings = digest.data?.flags ?? [];

  return (
    <div className="grid gap-9 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)] lg:gap-14">
      {(now || sales.isLoading) && (
        <section>
          {now ? (
            <button type="button" className="ask-note block w-full -rotate-[0.7deg] p-5 text-left" onClick={() => onOpen('All sales, today', TODAY)}>
              <span className="block">Sales so far today{today?.period_label?.replace(/^Today/, '')}</span>
              <span className="block text-[clamp(2.6rem,9vw,4rem)] leading-tight font-semibold text-neutral-text-dark tabular-nums">
                {inr(now.total)}
              </span>
              <span className="block">
                {now.total
                  ? changeLine(now.total - (now.previous_total ?? 0), now.change_pct, `last ${weekday(now.points[0]?.previous_date)} by this time`)
                  : 'No sales yet today'}
              </span>
              {days && (
                <>
                  <span className="mt-5 flex h-20 items-end gap-1.5" aria-hidden>
                    {days.points.map((p, i) => (
                      <span
                        key={i}
                        className={`flex-1 rounded-t bg-chart-1 ${i === days.points.length - 1 ? 'opacity-40' : ''}`}
                        style={{ height: `${((p.value ?? 0) / Math.max(1, ...days.points.map((d) => d.value ?? 0))) * 100}%` }}
                      />
                    ))}
                  </span>
                  <span className="mt-1 block text-sm text-neutral-text-light">
                    Last 7 days, including GST. Today is still going.
                  </span>
                </>
              )}
              <span className="mt-4 block font-semibold text-coffee-brown">Open today</span>
            </button>
          ) : (
            <div className="ask-note min-h-72 -rotate-[0.7deg] p-5" role="status">Adding up today…</div>
          )}
        </section>
      )}

      <div className="min-w-0 space-y-8">
        {(warnings.length > 0 || before || riser) && (
          <section>
            <h2>Worth a look</h2>
            <div className="mt-2 border-t border-neutral-border">
              {warnings.map((flag) => (
                <Row
                  key={flag.rule}
                  name={
                    <span className="flex items-start gap-2">
                      {flag.severity === 'warn' && <Warning size={18} weight="fill" className="mt-1 shrink-0 text-warning" aria-label="Warning" />}
                      <span>{flag.sentence}</span>
                    </span>
                  }
                />
              ))}
              {before && (
                <Row
                  name="Last week"
                  sub={changeLine(before.total - (before.previous_total ?? 0), before.change_pct, 'the week before')}
                  figure={inr(before.total)}
                  onOpen={() => onOpen('All sales, last week', LAST_WEEK)}
                />
              )}
              {riser && (
                <Row
                  name={riser.name}
                  sub={`${num(riser.quantity)} sold this month, was ${num(riser.previous_quantity)}: the biggest rise of any dish`}
                  onOpen={() => onOpen(riser.tap.label, riser.tap.plan)}
                />
              )}
            </div>
          </section>
        )}
        <section>
          <h2>Try asking</h2>
          <div className="mt-2 border-t border-neutral-border">
            {EXAMPLES.map((q) => <Row key={q} name={q} onOpen={() => onAsk(q)} />)}
          </div>
        </section>
      </div>
    </div>
  );
}

const trendOf = (block?: AnswerBlock) => (block?.type === 'trend' ? block.data : null);

const weekday = (iso?: string | null) =>
  iso ? new Date(`${iso}T00:00`).toLocaleDateString('en-IN', { weekday: 'long' }) : 'week';
