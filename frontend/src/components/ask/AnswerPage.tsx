// One answer: what to change, the sentence, then its blocks. What was asked comes first.

import { useState } from 'react';

import type { AnswerBlock, AskResponse, Change, Order, Plan } from '../../api/ask';
import { beforeWord, comparePlan, salesPlan } from './answer';
import Compare from './blocks/Compare';
import Ranking from './blocks/Ranking';
import Trend from './blocks/Trend';
import WhatChanged from './blocks/WhatChanged';
import { PeriodSheet, Pill, ScopeSheet, scopeName, Toggle } from './Controls';
import { Basis } from './parts';
import { ReportView } from './renderers';

/** A list swaps only with the ones that answer the same kind of question. */
const ORDERS: [Order, string][][] = [
  [['top', 'Best'], ['rising', 'Rising'], ['falling', 'Falling']],
  [['bottom', 'Sold least'], ['unsold', 'Didn’t sell']],
];

type SheetName = 'period' | 'scope' | 'side_a' | 'side_b' | 'versus';

export default function AnswerPage({
  response, onOpen, onChange, onRetry,
}: {
  response: AskResponse;
  onOpen: (title: string, plan: Plan) => void;
  onChange: (change: Change) => void;
  onRetry: () => void;
}) {
  const [sheet, setSheet] = useState<SheetName | null>(null);
  const { controls, plan } = response;
  const blocks = response.blocks ?? [];
  const [lead, ...rest] = blocks;
  const close = () => setSheet(null);
  const firstOf = (type: AnswerBlock['type']) => blocks.findIndex((b) => b.type === type);
  const trendPlan = plan?.blocks?.find((b) => b.type === 'trend');
  const headline = response.headline ?? lead?.caption;

  const draw = (block: AnswerBlock, i: number) => {
    if (block.error || !block.data) {
      return (
        <p className="mt-3">
          {block.error ?? 'This part couldn’t load.'}{' '}
          <button type="button" className="min-h-12 px-2 font-medium text-coffee-brown underline" onClick={onRetry}>
            Try again
          </button>
        </p>
      );
    }
    const opens = (tap: { label: string; plan: Plan }) => onOpen(tap.label, tap.plan);
    switch (block.type) {
      case 'trend':
        return (
          <>
            {controls && i === firstOf('trend') && (
              <div className="mt-4 mb-5 flex flex-wrap gap-2.5 empty:hidden">
                {controls.measure && (
                  <Toggle
                    label="Show"
                    options={[['sales', 'Sales'], ['quantity', 'Portions sold']]}
                    value={controls.measure}
                    onChange={(measure) => onChange({ measure })}
                  />
                )}
                {controls.compare_to && (
                  <Toggle
                    label="Compare with"
                    options={[['previous', beforeWord(block.data.bucket, block.data.points)], ['four_weeks', '4 weeks earlier']]}
                    value={controls.compare_to}
                    onChange={(compare_to) => onChange({ compare_to })}
                  />
                )}
              </div>
            )}
            {/* New days are new bars, so a bar picked before means nothing. */}
            <Trend key={block.period_label} block={block} data={block.data} onOpen={opens} />
          </>
        );
      case 'compare':
        return (
          <Compare
            data={block.data}
            plan={plan?.blocks[i]}
            onOpen={(side, name) => onOpen(name, salesPlan(side.scope, side.period))}
          />
        );
      case 'ranking':
        return (
          <>
            {controls?.order && i === firstOf('ranking') && (
              <div className="mt-3">
                <Toggle
                  label="Order"
                  options={ORDERS.find((group) => group.some(([order]) => order === controls.order))!}
                  value={controls.order}
                  onChange={(order) => onChange({ order })}
                />
              </div>
            )}
            <Ranking data={block.data} open={controls?.scope ?? null} onOpen={opens} />
          </>
        );
      case 'what_changed':
        return <WhatChanged data={block.data} onOpen={opens} />;
      default:
        return <div className="mt-4"><ReportView reportId={block.report_id ?? ''} data={block.data} /></div>;
    }
  };

  const basisOf = (block?: AnswerBlock) =>
    block && block.type !== 'report' && block.type !== 'what_changed' ? <Basis basis={block.data?.basis} /> : null;

  return (
    <>
      {controls && (controls.period || controls.scope || controls.sides) && (
        <div className="mb-5 flex flex-wrap gap-2">
          {controls.sides?.map((side, i) => (
            <Pill key={i} onClick={() => setSheet(i ? 'side_b' : 'side_a')}>{scopeName(side)}</Pill>
          ))}
          {controls.period && <Pill onClick={() => setSheet('period')}>{controls.period}</Pill>}
          {controls.scope && <Pill onClick={() => setSheet('scope')}>{scopeName(controls.scope)}</Pill>}
        </div>
      )}

      <div className={rest.length ? 'grid gap-9 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)] lg:gap-14' : 'max-w-2xl'}>
        <section className="min-w-0">
          <div aria-live="polite">
            {headline && <p className="max-w-[34em] text-xl leading-snug text-neutral-text-dark">{headline}</p>}
          </div>
          {basisOf(lead)}
          {!controls?.period && lead?.period_label && (
            <p className="text-sm text-neutral-text-muted">{lead.period_label}</p>
          )}
          {lead && draw(lead, 0)}
          {controls?.scope?.kind === 'dish' && trendPlan && (
            <button type="button" className="btn-secondary mt-5" onClick={() => setSheet('versus')}>
              Compare with another dish
            </button>
          )}
        </section>
        {rest.length > 0 && (
          <div className="min-w-0 space-y-9">
            {rest.map((block, i) => (
              <section key={i} className={block.type === 'what_changed' ? 'ask-note p-5' : undefined}>
                <h2 className="break-words">{block.title}</h2>
                {block.period_label && <p className="text-sm text-neutral-text-light">{block.period_label}</p>}
                {basisOf(block)}
                {draw(block, i + 1)}
              </section>
            ))}
          </div>
        )}
      </div>

      {sheet === 'period' && controls?.period && (
        <PeriodSheet now={controls.period} onPick={(period) => onChange({ period })} onClose={close} />
      )}
      {sheet === 'scope' && controls?.scope && (
        <ScopeSheet title="What to look at" now={controls.scope} onPick={(scope) => onChange({ scope })} onClose={close} />
      )}
      {(sheet === 'side_a' || sheet === 'side_b') && controls?.sides && (
        <ScopeSheet
          title="Compare what?"
          now={controls.sides[sheet === 'side_a' ? 0 : 1]}
          except={controls.sides[sheet === 'side_a' ? 1 : 0]}
          onPick={(scope) => onChange(sheet === 'side_a' ? { side_a: scope } : { side_b: scope })}
          onClose={close}
        />
      )}
      {sheet === 'versus' && controls?.scope && trendPlan && (
        <ScopeSheet
          title="Compare with"
          dishesOnly
          except={controls.scope}
          onPick={(other) =>
            onOpen(`${scopeName(controls.scope!)} or ${scopeName(other)}?`, comparePlan(controls.scope!, other, trendPlan.period))
          }
          onClose={close}
        />
      )}
    </>
  );
}
