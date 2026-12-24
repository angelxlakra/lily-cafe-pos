// Changing an answer in place: pills that open a sheet, and worded toggles.

import { CaretDown } from '@phosphor-icons/react';
import { useEffect, useRef, useState, type ReactNode } from 'react';

import type { PeriodOut, Scope } from '../../api/ask';
import { useMenuItems } from '../../hooks/useMenu';
import { ALL } from './answer';
import { Row } from './parts';

export const scopeName = (scope: Scope) =>
  scope.name ?? { all: 'All sales', food: 'Food', beverages: 'Beverages', category: '', dish: '' }[scope.kind];

export function Pill({ children, onClick }: { children: ReactNode; onClick: () => void }) {
  return (
    <button
      type="button"
      aria-haspopup="dialog"
      onClick={onClick}
      className="inline-flex min-h-12 max-w-full items-center gap-2 rounded-full border-[1.5px] border-neutral-border bg-cream px-4 py-1.5 text-left font-medium text-neutral-text-dark active:bg-neutral-border"
    >
      <span className="min-w-0 break-words">{children}</span>
      <CaretDown size={12} weight="bold" className="shrink-0" aria-hidden />
    </button>
  );
}

export function Toggle<T extends string>({
  label, options, value, onChange,
}: {
  label: string;
  options: [T, string][];
  value: T;
  onChange: (value: T) => void;
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className="inline-flex max-w-full divide-x-[1.5px] divide-neutral-border overflow-hidden rounded-[10px] border-[1.5px] border-neutral-border"
    >
      {options.map(([option, text]) => (
        <button
          key={option}
          type="button"
          aria-pressed={option === value}
          onClick={() => option !== value && onChange(option)}
          className={`min-h-12 px-3.5 text-[15px] leading-tight font-medium focus-visible:-outline-offset-4 ${
            option === value ? 'bg-coffee-brown text-cream focus-visible:outline-cream' : 'text-neutral-text-light'
          }`}
        >
          {text}
        </button>
      ))}
    </div>
  );
}

/** A native dialog: the browser keeps the focus inside, closes it on Escape and returns the focus after. */
export function Sheet({
  title, onClose, children,
}: {
  title: string;
  onClose: () => void;
  children: (close: (then: () => void) => void) => ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (!dialog.current?.open) dialog.current?.showModal();
  }, []);
  // Closing first gives the focus back to the pill before the page changes.
  const close = (then?: () => void) => {
    dialog.current?.close();
    then?.();
  };
  return (
    <dialog
      ref={dialog}
      aria-label={title}
      onClose={onClose}
      onClick={(e) => e.target === e.currentTarget && close()}
      className="ask-sheet m-auto max-h-[80dvh] w-[min(440px,calc(100vw-24px))] overflow-y-auto rounded-2xl border border-neutral-border bg-off-white text-neutral-text-body max-sm:mb-3"
    >
      <div className="p-4">
        <div className="mb-2 flex items-center justify-between gap-3">
          <h2>{title}</h2>
          <button type="button" className="min-h-12 px-2 font-medium text-neutral-text-light" onClick={() => close()}>
            Close
          </button>
        </div>
        {children(close)}
      </div>
    </dialog>
  );
}

const PERIODS = [
  ['today', 'Today'],
  ['yesterday', 'Yesterday'],
  ['this_week', 'This week'],
  ['last_week', 'Last week'],
  ['last_7_days', 'Last 7 days'],
  ['this_month', 'This month'],
  ['last_month', 'Last month'],
  ['last_30_days', 'Last 30 days'],
  ['this_year', 'This year'],
  ['all_time', 'All time'],
];

export function PeriodSheet({ now, onPick, onClose }: { now: string; onPick: (p: PeriodOut) => void; onClose: () => void }) {
  return (
    <Sheet title="Which days?" onClose={onClose}>
      {(close) => (
        <>
          <p className="text-sm text-neutral-text-light">Now showing: {now}</p>
          {PERIODS.map(([name, text]) => (
            <Row key={name} name={text} onOpen={() => close(() => onPick({ kind: 'named', name }))} />
          ))}
        </>
      )}
    </Sheet>
  );
}

export function ScopeSheet({
  title, now, except, dishesOnly, onPick, onClose,
}: {
  title: string;
  now?: Scope;
  /** The other side of a comparison. */
  except?: Scope;
  dishesOnly?: boolean;
  onPick: (scope: Scope) => void;
  onClose: () => void;
}) {
  const { data: menu, isLoading, isError } = useMenuItems();
  const [search, setSearch] = useState('');

  // Menu items that share a name count as one dish.
  const dishes = [...new Map((menu ?? []).map((item) => [item.name, item.category?.name])).entries()]
    .sort(([a], [b]) => a.localeCompare(b));
  const categories = [...new Set(dishes.map(([, category]) => category).filter(Boolean))].sort();
  const options: { scope: Scope; sub?: string }[] = [
    ...(dishesOnly
      ? []
      : [
          { scope: ALL, sub: 'Everything on the menu' },
          { scope: { kind: 'food', name: null } as Scope },
          { scope: { kind: 'beverages', name: null } as Scope },
          ...categories.map((name) => ({ scope: { kind: 'category', name } as Scope, sub: 'Category' })),
        ]),
    ...dishes.map(([name, category]) => ({ scope: { kind: 'dish', name } as Scope, sub: category })),
  ];
  const same = (a: Scope, b?: Scope) => a.kind === b?.kind && a.name === b.name;
  const wanted = search.trim().toLowerCase();
  const found = options.filter(({ scope }) => !same(scope, except) && scopeName(scope).toLowerCase().includes(wanted));

  return (
    <Sheet title={title} onClose={onClose}>
      {(close) => (
        <>
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Find a dish…"
            aria-label="Find a dish"
            className="input-field mb-2"
          />
          {found.map(({ scope, sub }) => (
            <Row
              key={`${scope.kind} ${scope.name}`}
              name={scopeName(scope)}
              sub={sub}
              figure={same(scope, now) ? 'Now' : undefined}
              onOpen={() => close(() => onPick(scope))}
            />
          ))}
          {isLoading && <p className="py-3">Loading the menu…</p>}
          {isError && <p className="py-3">The menu couldn’t load. Close this and try again.</p>}
          {!isLoading && !isError && found.length === 0 && <p className="py-3">Nothing on the menu matches “{search}”.</p>}
        </>
      )}
    </Sheet>
  );
}
