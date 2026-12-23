// Small pieces shared by every part of the Ask page.

import { CaretRight } from '@phosphor-icons/react';
import type { ReactNode } from 'react';

import type { Unit } from '../../api/ask';
import { inr, num } from './format';

export const amount = (value: number | null, unit: Unit) => (unit === 'rupees' ? inr(value) : num(value));

export const signed = (value: number, text: string) => `${value < 0 ? '−' : '+'}${text}`;

/** One line of a list: a button when it opens something. */
export function Row({
  name, sub, figure, share, current, onOpen,
}: {
  name: ReactNode;
  sub?: ReactNode;
  figure?: ReactNode;
  /** 0 to 1: a bar under the line. */
  share?: number;
  current?: boolean;
  onOpen?: () => void;
}) {
  const inside = (
    <>
      <span className="min-w-0">
        <span className={`block font-medium break-words ${current ? 'underline underline-offset-4' : ''}`}>{name}</span>
        {sub && <span className="block text-sm leading-snug text-neutral-text-light">{sub}</span>}
      </span>
      <span className="font-semibold tabular-nums whitespace-nowrap">{figure}</span>
      {onOpen ? <CaretRight size={12} weight="bold" className="text-neutral-text-muted" aria-hidden /> : <span />}
      {share !== undefined && (
        <span className="col-span-full h-1.5 rounded-full bg-neutral-border/40">
          <span className="block h-full rounded-full bg-chart-1" style={{ width: `${share * 100}%` }} />
        </span>
      )}
    </>
  );
  return onOpen ? (
    <button type="button" className="ask-row" onClick={onOpen}>{inside}</button>
  ) : (
    <div className="ask-row" aria-current={current || undefined}>{inside}</div>
  );
}

export function Notes({ notes }: { notes: string[] }) {
  if (!notes.length) return null;
  return <p className="mt-2 text-sm text-neutral-text-muted">{notes.join('. ')}.</p>;
}

/** Which money this is: whole bills carry GST, parts of the menu don't. */
export function Basis({ basis }: { basis?: string | null }) {
  if (!basis) return null;
  return <p className="text-sm text-neutral-text-muted">{basis === 'incl GST' ? 'Bills including GST' : 'Item sales before GST'}</p>;
}

export function Key({ items }: { items: { colour: string; label: string }[] }) {
  return (
    <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-sm text-neutral-text-light">
      {items.map(({ colour, label }) => (
        <span key={label} className="flex items-center gap-2">
          <span className={`size-3 shrink-0 rounded-[3px] ${colour}`} />
          {label}
        </span>
      ))}
    </div>
  );
}
