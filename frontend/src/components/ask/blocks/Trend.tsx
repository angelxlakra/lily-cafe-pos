// Sales over time. Bars are plain elements, not Recharts, so each one is a real button.

import { useRef, useState } from 'react';

import type { AnswerBlock, Tap, TrendData } from '../../../api/ask';
import { shortAmount } from '../answer';
import { amount, Key, Notes, Row } from '../parts';

export default function Trend({ block, data, onOpen }: { block: AnswerBlock; data: TrendData; onOpen: (tap: Tap) => void }) {
  const { points, unit } = data;
  // Past a week the bars are too thin for a finger: a tap picks one, and a full-size row under the chart opens it.
  const thin = points.length > 7;
  const lastSold = points.reduce((last, p, i) => (p.value ? i : last), 0);
  const [chosen, setChosen] = useState<number | null>(null);
  const picked = Math.min(chosen ?? lastSold, points.length - 1);
  const bars = useRef<HTMLDivElement>(null);

  const highest = Math.max(...points.flatMap((p) => [p.value ?? 0, p.previous ?? 0]));
  const height = (value: number | null) => `${((value ?? 0) / highest) * 88}%`;
  const every = Math.ceil(points.length / 5);
  const compared = block.compare_label !== null;

  const said = (i: number) => {
    const { label, value, previous } = points[i];
    const was = !compared ? '' : previous === null ? '' : `, was ${amount(previous, unit)}`;
    return `${label}: ${value === null ? 'nothing yet' : amount(value, unit)}${was}`;
  };
  const pick = (i: number, focus = false) => {
    const next = Math.max(0, Math.min(points.length - 1, i));
    setChosen(next);
    if (focus) (bars.current?.children[next] as HTMLElement | undefined)?.focus();
  };

  if (!highest) return <Notes notes={data.notes} />;
  return (
    <div>
      <div
        ref={bars}
        role="group"
        aria-label={data.summary}
        className="grid h-[236px] auto-cols-fr grid-flow-col border-b-[1.5px] border-neutral-border lg:h-[290px]"
        onKeyDown={(e) => {
          const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
          if (!thin || !step) return;
          e.preventDefault();
          pick(picked + step, true);
        }}
      >
        {points.map((point, i) => {
          const tap = point.tap;
          const inside = (
            <>
              {compared && (
                <span
                  className="absolute bottom-0 w-[74%] max-w-16 rounded-t bg-neutral-border transition-[height] duration-200 ease-settle motion-reduce:transition-none"
                  style={{ height: height(point.previous) }}
                />
              )}
              <span
                className={`absolute bottom-0 max-w-10 rounded-t bg-chart-1 transition-[height] duration-200 ease-settle motion-reduce:transition-none ${thin ? 'w-[60%]' : 'w-[46%]'}`}
                style={{ height: height(point.value) }}
              />
              {!thin && point.value !== null && (
                <span
                  className="absolute text-[13px] font-semibold whitespace-nowrap text-neutral-text-dark tabular-nums"
                  style={{ bottom: `calc(${height(Math.max(point.value, point.previous ?? 0))} + 3px)` }}
                >
                  {shortAmount(point.value, unit)}
                </span>
              )}
            </>
          );
          const shape = 'relative flex h-full min-w-0 justify-center rounded-t-lg';
          if (!thin && !tap) return <div key={i} role="img" aria-label={said(i)} className={shape}>{inside}</div>;
          return (
            <button
              key={i}
              type="button"
              aria-label={thin ? said(i) : `${said(i)}. Open`}
              aria-pressed={thin ? i === picked : undefined}
              tabIndex={thin && i !== picked ? -1 : undefined}
              onClick={() => (thin ? pick(i) : tap && onOpen(tap))}
              className={`${shape} touch-manipulation ${thin && i === picked ? 'bg-cream' : 'hover:bg-cream active:bg-cream'}`}
            >
              {inside}
            </button>
          );
        })}
      </div>
      <div className="grid auto-cols-fr grid-flow-col pt-1.5 text-center text-[13px] leading-tight text-neutral-text-light" aria-hidden>
        {points.map((point, i) => (
          <span key={i} className={thin ? 'relative h-4' : 'min-w-0 px-0.5'}>
            {thin ? i % every === 0 && <span className="absolute left-0 whitespace-nowrap">{shortLabel(point.label, data.bucket)}</span> : <TwoLines label={point.label} day={data.bucket === 'day'} />}
          </span>
        ))}
      </div>

      {thin && (
        <div className="mt-2 border-t border-neutral-border">
          <Row
            name={points[picked].label}
            sub={compared && points[picked].previous !== null ? `was ${amount(points[picked].previous, unit)}` : undefined}
            figure={points[picked].value === null ? 'Nothing yet' : amount(points[picked].value, unit)}
            onOpen={points[picked].tap ? () => onOpen(points[picked].tap!) : undefined}
          />
        </div>
      )}

      <Key
        items={[
          { colour: 'bg-chart-1', label: block.period_label ?? 'All time' },
          ...(compared ? [{ colour: 'bg-neutral-border', label: block.compare_label! }] : []),
        ]}
      />
      {data.bucket !== 'part' && (
        <p className="mt-2 text-sm text-neutral-text-muted">
          {thin ? `Tap a bar to see that ${data.bucket}.` : `Tap a bar to open that ${data.bucket}.`}
        </p>
      )}
      <Notes notes={data.notes} />
      {data.adds_up && (
        <details className="mt-4 rounded-xl border border-neutral-border bg-off-white">
          <summary className="min-h-12 cursor-pointer px-4 py-3 font-medium text-neutral-text-dark">How this adds up</summary>
          <p className="px-4 pb-3">{sum(data.adds_up.now)}</p>
          <p className="px-4 pb-3">Before: {sum(data.adds_up.before)}</p>
        </details>
      )}
    </div>
  );
}

/** "Tue" over "15 Dec", so every day reads the same however wide the bar is. */
const TwoLines = ({ label, day }: { label: string; day: boolean }) => {
  const [first, ...rest] = label.split(' ');
  return day ? <span className="whitespace-nowrap">{first}<br />{rest.join(' ')}</span> : <>{label}</>;
};

const sum = (s: { orders: number; average_order: number; sales: number }) =>
  s.orders
    ? `${s.orders.toLocaleString('en-IN')} ${s.orders === 1 ? 'order' : 'orders'} at about ${amount(s.average_order, 'rupees')} each = ${amount(s.sales, 'rupees')}`
    : 'no orders';

/** "Tue 15 Dec" → "15 Dec", "Week of 7 Dec" → "7 Dec", "Dec 2026" → "Dec". */
const shortLabel = (label: string, bucket: string) =>
  bucket === 'month' ? label.split(' ')[0] : label.split(' ').slice(-2).join(' ');
