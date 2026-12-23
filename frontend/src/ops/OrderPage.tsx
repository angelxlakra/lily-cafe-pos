/**
 * The one place tomorrow's ordering happens. Each vendor lists what comes every
 * day and what's low, already ticked, with the rest of what they sell to add
 * from. The ticks write the WhatsApp message (copy-paste on purpose: it works in
 * whichever app the vendor uses) and, for a vendor bought from on the morning
 * run, go straight onto tomorrow's run. Due items with no vendor collect under
 * Unassigned, so vendor setup never hides an alert. See docs/INVENTORY_PLAN.md.
 */

import { useUnsavedChanges } from '../hooks/useUnsavedChanges';
import { useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { CaretDown } from '@phosphor-icons/react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import LoadingSpinner from '../components/LoadingSpinner';
import { useAuth } from '../hooks/useAuth';
import { inventoryApi } from '../api/inventory';
import { describeApiError } from '../utils/apiError';
import { formatQty } from '../utils/countQuantity';
import { toast } from '../utils/toast';
import {
  expandTemplate, groupOrders, isDaily, parseOrderQuantity, showAmount, splitMorningRun, startQuantity, unitFor,
  type OrderGroup, type OrderLine,
} from '../utils/orderMessage';
import { isFixedPrice, useMarketRun, useMergeMarketRunPlan, type MarketRunLine } from './marketRunApi';
import type { InventoryItem, Vendor } from '../types/inventory';

/** What the owner changed on a row; anything missing is still the suggestion. */
type Edit = { on?: boolean; lily?: string; marys?: string };
type Edits = Record<number, Edit>;

// Kept through the trip to WhatsApp: a phone may drop this page while another app is open.
// So are which cards are open, so the owner comes back to the order they were on.
const draftKey = (day: string) => `vendor-orders:${day}`;
const openKey = (day: string) => `vendor-orders-open:${day}`;
function readStored<T extends object>(key: string): T {
  try {
    return JSON.parse(sessionStorage.getItem(key) ?? '{}');
  } catch {
    return {} as T;
  }
}
function store(key: string, value: object) {
  try {
    sessionStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Storage off: it lasts until the page is left.
  }
}

const dayLabel = (day: string) =>
  new Date(`${day}T00:00`).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' });
const text = (value: number | string | null | undefined) => (Number(value ?? 0) > 0 ? String(Number(value)) : '');
/** A typed amount: blank is 0, null can't be read. Two places, which is what stock keeps. */
const amount = (typed: string): number | null => {
  if (/^\s*0*\.?0*\s*$/.test(typed)) return 0;
  const value = parseOrderQuantity(typed);
  return value === null ? null : Math.round(value * 100) / 100;
};

export default function OrderPage() {
  // "Tomorrow" is the server's, which counts anything before 4 am as the night before.
  const { data: today, error } = useMarketRun();
  if (error && !today) return <p role="alert" className="err">{describeApiError(error)}</p>;
  if (!today) return <p className="muted"><LoadingSpinner /> Loading…</p>;
  return <Orders key={today.tomorrow} day={today.tomorrow} />;
}

function Orders({ day }: { day: string }) {
  const { isOwner } = useAuth();
  const itemsQuery = useQuery({
    queryKey: ['inventory', 'items', { is_active: true }],
    queryFn: () => inventoryApi.getItems({ is_active: true }),
  });
  const vendorsQuery = useQuery({ queryKey: ['inventory', 'vendors'], queryFn: inventoryApi.getVendors });
  const runQuery = useMarketRun(day);
  const items = itemsQuery.data?.items;
  const vendors = vendorsQuery.data;
  const groups = useMemo(() => groupOrders(items ?? [], vendors ?? []), [items, vendors]);

  const [edits, setEdits] = useState<Edits>(() => readStored(draftKey(day)));
  const change = (next: (current: Edits) => Edits) => setEdits(current => {
    const edited = next(current);
    store(draftKey(day), edited);
    return edited;
  });
  // Cards the owner opened or closed by hand; the rest follow VendorOrder's default.
  const [opened, setOpened] = useState<Record<string, boolean>>(() => readStored(openKey(day)));
  const setOpen = (key: string, open: boolean | undefined) => setOpened(current => {
    const { [key]: _, ...rest } = current;
    const next = open === undefined ? rest : { ...rest, [key]: open };
    store(openKey(day), next);
    return next;
  });

  const error = itemsQuery.error ?? vendorsQuery.error ?? runQuery.error;
  // A run remembered from an earlier visit isn't enough to edit from.
  if (!items || !vendors || !runQuery.data || runQuery.isPlaceholderData) {
    if (error) return <p role="alert" className="err">{describeApiError(error)}</p>;
    return <p className="muted"><LoadingSpinner /> Loading…</p>;
  }

  const lowCount = items.filter(item => item.is_low_stock).length;
  const { morning, others } = splitMorningRun(groups);
  const card = (group: OrderGroup<InventoryItem>) => {
    const key = String(group.vendor?.id ?? 'unassigned');
    return (
      <VendorOrder
        key={key}
        group={group}
        day={day}
        runLines={group.vendor?.on_morning_run ? runQuery.data.run?.lines ?? [] : null}
        isOwner={isOwner}
        edits={edits}
        open={opened[key]}
        onOpen={open => setOpen(key, open)}
        onEdit={(id, edit) => change(current => ({ ...current, [id]: { ...current[id], ...edit } }))}
        onSaved={ids => change(current =>
          Object.fromEntries(Object.entries(current).filter(([id]) => !ids.includes(Number(id)))))}
      />
    );
  };

  return (
    <div className="ops-order">
      <div>
        <h1>Vendor orders</h1>
        <p>
          For {dayLabel(day)}.{' '}
          {lowCount === 0 ? 'Nothing is low.' : `${lowCount} ${lowCount === 1 ? 'item is' : 'items are'} low.`}{' '}
          Tap a vendor to open their order. Everyday and low items are already ticked: check the amounts, then copy the message into WhatsApp.
        </p>
        <p className="muted">Low items start at enough to reach twice the alert level.</p>
        {isOwner && !vendors.some(v => v.on_morning_run) && (
          <p className="muted">
            Buying from a market in the morning? <Link to="/admin/ops/vendors">Set that vendor to Morning run</Link> to send their items to the run from here.
          </p>
        )}
      </div>

      {morning.length > 0 && (
        <section aria-labelledby="order-morning" className="ops-order-group">
          <h2 id="order-morning">Morning run</h2>
          {morning.map(card)}
        </section>
      )}
      {others.length > 0 && (
        <section aria-labelledby="order-others" className="ops-order-group">
          <h2 id="order-others">{morning.length > 0 ? 'Other vendors' : 'Vendors'}</h2>
          {others.map(card)}
        </section>
      )}
    </div>
  );
}

interface Row {
  item: InventoryItem;
  on: boolean;
  lily: string;
  marys: string;
  /** null when an amount can't be read. */
  total: number | null;
  line?: MarketRunLine;
  /** Already bought or delivered: the run can't change it any more. */
  locked: boolean;
}

interface VendorOrderProps {
  group: OrderGroup<InventoryItem>;
  day: string;
  /** Tomorrow's run, or null for a vendor who delivers. */
  runLines: MarketRunLine[] | null;
  isOwner: boolean;
  edits: Edits;
  /** Set when the owner opened or closed this card; undefined follows the default. */
  open: boolean | undefined;
  onOpen: (open: boolean | undefined) => void;
  onEdit: (id: number, edit: Edit) => void;
  onSaved: (ids: number[]) => void;
}

function VendorOrder({ group, day, runLines, isOwner, edits, open, onOpen, onEdit, onSaved }: VendorOrderProps) {
  const { vendor } = group;
  const merge = useMergeMarketRunPlan();
  const [copied, setCopied] = useState(false);
  const [showMore, setShowMore] = useState(false);
  const [editingDaily, setEditingDaily] = useState(false);
  const [checked, setChecked] = useState(false);
  const messageRef = useRef<HTMLPreElement>(null);
  const onRun = runLines !== null;
  const cardId = `order-${vendor?.id ?? 'unassigned'}`;

  const lineFor = new Map(runLines?.map(line => [line.item_id, line]));
  const everything = [...group.daily, ...group.low, ...group.more];
  // Once this vendor is on the run, the run says what's ordered, not the suggestions.
  const planned = everything.some(item => lineFor.has(item.id));

  const toRow = (item: InventoryItem): Row => {
    const line = lineFor.get(item.id);
    const locked = !!line && line.status !== 'planned';
    const edit = locked ? {} : edits[item.id] ?? {};
    const on = edit.on ?? (planned ? !!line : isDaily(item) || item.is_low_stock);
    if (item.count_mode === 'presence') return { item, on, lily: '1', marys: '', total: 1, line, locked };
    const lily = edit.lily ?? text(line ? line.planned_lily_qty : startQuantity(item));
    const marys = onRun ? edit.marys ?? text(line ? line.planned_marys_qty : item.daily_marys_qty) : '';
    const [l, m] = [amount(lily), amount(marys)];
    return { item, on, lily, marys, total: l === null || m === null ? null : l + m, line, locked };
  };
  const rows = new Map(everything.map(item => [item.id, toRow(item)]));
  const ticked = [...rows.values()].filter(row => row.on);
  const needsAmount = (row: Row) => row.on && !row.locked && (row.total === null || (onRun && row.total === 0));

  const lines: OrderLine[] = ticked.map(({ item, total }) => ({
    name: item.name,
    unit: item.unit,
    quantity: item.count_mode === 'presence' || !total ? null : total,
  }));
  const message = expandTemplate(vendor?.message_template, { vendor: vendor?.name ?? '', date: new Date(), lines });

  // Only what differs from the run is sent, so nobody else's change to it is undone.
  const changes = onRun ? [...rows.values()].filter(row => !row.locked && (row.line
    ? !row.on || (row.item.count_mode !== 'presence'
      && (amount(row.lily) !== Number(row.line.planned_lily_qty) || amount(row.marys) !== Number(row.line.planned_marys_qty)))
    : row.on)) : [];

  const addToRun = () => {
    setChecked(true);
    if (ticked.some(needsAmount)) return;
    merge.mutate({
      runDate: day,
      lines: changes.map(row => ({
        item_id: row.item.id,
        planned_lily_qty: row.on ? amount(row.lily) ?? 0 : 0,
        planned_marys_qty: row.on ? amount(row.marys) ?? 0 : 0,
        is_fixed_price: isFixedPrice(row.item.name),
      })),
    }, {
      onSuccess: () => {
        setChecked(false);
        onSaved(everything.map(item => item.id));
        onOpen(undefined); // back to the default: on the run, so it folds to its summary
        toast.success(`${vendor!.name}: ${dayLabel(day)} run updated`);
      },
    });
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(message);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      // No clipboard (an old browser or an app view): select it so a long-press copies it.
      const range = document.createRange();
      if (messageRef.current) {
        range.selectNodeContents(messageRef.current);
        window.getSelection()?.removeAllRanges();
        window.getSelection()?.addRange(range);
      }
      toast.error("Couldn't copy automatically", { description: 'The message is selected. Copy it from there.' });
    }
  };

  // A morning run vendor is done once the run has their order and nothing here differs from it.
  // Done, they fold to a summary; until then, with something to order, they stay open.
  // Every other vendor opens on a tap.
  const done = onRun && planned && changes.length === 0;
  const isOpen = open ?? (onRun && !done && ticked.length > 0);
  const name = vendor ? vendor.name : 'Unassigned';
  const lowCount = [...group.daily, ...group.low].filter(item => item.is_low_stock).length;
  const summary = done
    ? `On the run for ${dayLabel(day)} · ${ticked.length} ${ticked.length === 1 ? 'item' : 'items'}`
    : [lowCount > 0 && `${lowCount} low`, ticked.length > 0 && `${ticked.length} to order`].filter(Boolean).join(' · ') || 'Nothing low';
  const bodyId = `${cardId}-body`;

  const section = (title: string, list: InventoryItem[]) => list.length > 0 && (
    <>
      <h4>{title}</h4>
      <ul className="ops-order-lines">
        {list.map(item => {
          const row = rows.get(item.id)!;
          return (
            <OrderRow
              key={item.id}
              item={item}
              note={[
                stockNote(item),
                isDaily(item) && `every day ${dailyText(item, onRun)}`,
                row.locked ? 'already bought' : planned && !row.line && !row.on && (item.is_low_stock || isDaily(item)) && 'not on the run',
              ]}
              row={row}
              split={onRun}
              disabled={row.locked}
              problem={row.on && (row.total === null || (checked && needsAmount(row)))}
              onChange={edit => onEdit(item.id, edit)}
            />
          );
        })}
      </ul>
    </>
  );

  return (
    <section aria-labelledby={cardId} className="ops-approve">
      <div className="chg">
        <div className="top">
          <h3 id={cardId}>
            <button type="button" className="ops-order-head" aria-expanded={isOpen} aria-controls={bodyId} onClick={() => onOpen(!isOpen)}>
              <CaretDown size={18} weight="bold" aria-hidden="true" className={isOpen ? 'open' : undefined} />
              <span>
                <span className="nm">{name}</span>
                <span className="muted">{summary}</span>
              </span>
            </button>
          </h3>
          {done && (
            <button type="button" className="btn ghost" onClick={() => onOpen(!isOpen)} aria-label={`${isOpen ? 'Close' : 'Preview'} ${name} order`}>
              {isOpen ? 'Close' : 'Preview'}
            </button>
          )}
        </div>

        {/* Hidden, not removed: a half-edited card keeps its state while folded. */}
        <div id={bodyId} hidden={!isOpen}>
        {vendor ? (
          <VendorPhone vendor={vendor} canEdit={isOwner} />
        ) : (
          <p className="muted">
            No usual vendor set.{' '}
            {isOwner && <Link to="/admin/ops/setup">Set vendors in Items and categories</Link>}
          </p>
        )}

        {editingDaily ? (
          <EverydayEditor items={everything} split={onRun} onDone={() => setEditingDaily(false)} />
        ) : (
          <>
            {section('Every day', group.daily)}
            {section('Low', group.low)}
            {group.daily.length + group.low.length === 0 && <p className="muted">Nothing low here.</p>}
            {/* Folded away, what was picked from here still shows. */}
            {section('More from this vendor', showMore ? group.more : group.more.filter(item => rows.get(item.id)!.on))}
            <div className="ops-order-tools">
              {group.more.length > 0 && (
                <button type="button" className="linkish" aria-expanded={showMore} onClick={() => setShowMore(open => !open)}>
                  {showMore ? 'Show fewer' : `Show all ${group.more.length} other items`}
                </button>
              )}
              {isOwner && vendor && (
                <button type="button" className="linkish" onClick={() => setEditingDaily(true)}>Change everyday items</button>
              )}
            </div>

            {lines.length > 0 && (
              <div className="ops-msg">
                <pre ref={messageRef} aria-label={`Message to ${vendor?.name ?? 'an unassigned vendor'}`}>{message}</pre>
                <button
                  type="button" className="btn ghost" onClick={copy}
                  aria-label={vendor ? `Copy message for ${vendor.name}` : 'Copy message'}
                >
                  {copied ? 'Copied' : 'Copy'}
                </button>
              </div>
            )}
            <span className="sr-only" aria-live="polite">{copied ? 'Message copied' : ''}</span>

            {onRun && (
              <div className="ops-order-run">
                {changes.length > 0 && isOwner && (
                  <button type="button" className="btn" onClick={addToRun} disabled={merge.isPending}>
                    {merge.isPending ? 'Saving…' : `${planned ? 'Update' : 'Add to'} ${dayLabel(day)} run`}
                  </button>
                )}
                {planned && changes.length === 0 && (
                  <span role="status">On the run for {dayLabel(day)} · {ticked.length} {ticked.length === 1 ? 'item' : 'items'}</span>
                )}
                {planned && <Link to={`/admin/ops/run?day=${day}`}>Open morning run</Link>}
                {changes.length > 0 && !isOwner && <span className="muted">Only the owner can change the morning run. This changes the message.</span>}
              </div>
            )}
            {ticked.some(row => row.total === null)
              ? <p role="alert" className="err">Enter amounts as plain numbers, like 2 or 0.25.</p>
              : checked && ticked.some(needsAmount) && <p role="alert" className="err">Enter an amount for every ticked item, or untick it.</p>}
            {merge.isError && <p role="alert" className="err">Not added to the run. {describeApiError(merge.error)}</p>}
          </>
        )}
        </div>
      </div>
    </section>
  );
}

function stockNote(item: InventoryItem): string {
  if (item.count_mode === 'presence') return Number(item.current_quantity) > 0 ? 'Have it' : 'Out';
  const left = `${formatQty(item.current_quantity)} ${unitFor(item.unit, Number(item.current_quantity))} left`;
  return Number(item.min_threshold) > 0 ? `${left} · alert below ${formatQty(item.min_threshold)}` : left;
}

/** "250 g", or "250 g, Mary's 100 g" where the two are bought together. */
function dailyText(item: InventoryItem, split: boolean): string {
  if (item.count_mode === 'presence') return '';
  const lily = Number(item.daily_qty ?? 0), marys = split ? Number(item.daily_marys_qty ?? 0) : 0;
  return [lily > 0 && showAmount(lily, item.unit), marys > 0 && `Mary's ${showAmount(marys, item.unit)}`].filter(Boolean).join(', ');
}

/** One item: tick, name, and how much (Lily and Mary's apart on the morning run). Typing an amount ticks it. */
function OrderRow({ item, note, row, split, disabled = false, problem, onChange }: {
  item: InventoryItem;
  note: (string | false)[];
  row: { on: boolean; lily: string; marys: string };
  split: boolean;
  disabled?: boolean;
  problem: boolean;
  onChange: (edit: Edit) => void;
}) {
  const checkboxId = `order-include-${item.id}`;
  const box = (key: 'lily' | 'marys', label: string) => (
    <label className="amt">
      {split && <span>{label}</span>}
      <input
        inputMode="decimal"
        value={row[key]}
        disabled={disabled}
        aria-invalid={problem || undefined}
        onChange={event => onChange({ [key]: event.target.value, on: true })}
        aria-label={split ? `${item.name} for ${label}` : `How much ${item.name} to order`}
      />
    </label>
  );
  return (
    <li>
      <input id={checkboxId} type="checkbox" checked={row.on} disabled={disabled} onChange={() => onChange({ on: !row.on })} />
      <label htmlFor={checkboxId}>
        <span className="nm">{item.name}</span>
        <span className="muted">{note.filter(Boolean).join(' · ')}</span>
      </label>
      {item.count_mode !== 'presence' && (
        <span className="qty">
          {box('lily', 'Lily')}
          {split && box('marys', "Mary's")}
          <span className="muted">{unitFor(item.unit, 2)}</span>
        </span>
      )}
    </li>
  );
}

/** Which of this vendor's items come every day, and how much. Unticking one is how an everyday item is removed. */
function EverydayEditor({ items, split, onDone }: { items: InventoryItem[]; split: boolean; onDone: () => void }) {
  const queryClient = useQueryClient();
  const [edits, setEdits] = useState<Edits>({});
  const [checked, setChecked] = useState(false);
  const rows = items.map(item => ({
    item, on: isDaily(item), lily: text(item.daily_qty), marys: text(item.daily_marys_qty), ...edits[item.id],
  }));
  const wanted = (row: typeof rows[number]) => {
    if (!row.on) return { daily_qty: null, daily_marys_qty: null };
    if (row.item.count_mode === 'presence') return { daily_qty: 1, daily_marys_qty: null };
    // A vendor who delivers has no Mary's box: what was set there stays as it is.
    return { daily_qty: amount(row.lily) || null, daily_marys_qty: amount(row.marys) || null };
  };
  const bad = (row: typeof rows[number]) => row.on && row.item.count_mode !== 'presence'
    && (amount(row.lily) === null || amount(row.marys) === null || !(wanted(row).daily_qty || (split && wanted(row).daily_marys_qty)));
  const changed = rows.filter(row => {
    const next = wanted(row);
    return (next.daily_qty ?? 0) !== Number(row.item.daily_qty ?? 0) || (next.daily_marys_qty ?? 0) !== Number(row.item.daily_marys_qty ?? 0)
      || bad(row);
  });
  useUnsavedChanges(changed.length > 0);

  const save = useMutation({
    mutationFn: () => inventoryApi.bulkUpdateItems(changed.map(row => ({ id: row.item.id, ...wanted(row) }))),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['inventory', 'items'] });
      toast.success('Everyday items saved');
      onDone();
    },
  });

  return (
    <form onSubmit={event => {
      event.preventDefault();
      setChecked(true);
      if (rows.some(bad)) return;
      if (changed.length === 0) onDone(); else save.mutate();
    }}>
      <h4>Everyday items</h4>
      <p className="muted">Tick what comes every day, even when it isn't low, and how much. Untick one to stop it.</p>
      <ul className="ops-order-lines">
        {rows.map(row => (
          <OrderRow
            key={row.item.id}
            item={row.item}
            note={[stockNote(row.item)]}
            row={row}
            split={split}
            problem={checked && bad(row)}
            onChange={edit => setEdits(current => ({ ...current, [row.item.id]: { ...current[row.item.id], ...edit } }))}
          />
        ))}
      </ul>
      {checked && rows.some(bad) && <p role="alert" className="err">Enter an amount for every ticked item, or untick it.</p>}
      {save.isError && <p role="alert" className="err">Not saved. {describeApiError(save.error)}</p>}
      <div className="acts">
        <button type="submit" className="btn" disabled={save.isPending}>{save.isPending ? 'Saving…' : 'Save everyday items'}</button>
        <button type="button" className="btn ghost" onClick={onDone} disabled={save.isPending}>Cancel</button>
      </div>
    </form>
  );
}

/** The vendor's number, shown so the owner knows who to paste to. The owner can add or fix it here. */
function VendorPhone({ vendor, canEdit }: { vendor: Vendor; canEdit: boolean }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(vendor.phone ?? '');
  useUnsavedChanges(editing && value !== (vendor.phone ?? ''));
  const [saving, setSaving] = useState(false);
  const inputId = `vendor-phone-${vendor.id}`;

  const save = async () => {
    setSaving(true);
    try {
      await inventoryApi.updateVendor(vendor.id, { phone: value.trim() || null });
      await queryClient.invalidateQueries({ queryKey: ['inventory', 'vendors'] });
      setEditing(false);
    } catch (error) {
      toast.error('Phone not saved', { description: describeApiError(error) });
    } finally {
      setSaving(false);
    }
  };

  if (editing) {
    return (
      <form className="ops-actions" onSubmit={event => { event.preventDefault(); save(); }}>
        <label htmlFor={inputId} className="sr-only">Phone for {vendor.name}</label>
        <input id={inputId} type="tel" value={value} onChange={event => setValue(event.target.value)} autoFocus />
        <button type="submit" className="btn" disabled={saving}>{saving ? 'Saving…' : 'Save'}</button>
        <button type="button" className="btn ghost" onClick={() => setEditing(false)}>Cancel</button>
      </form>
    );
  }
  return (
    <p className="muted">
      {vendor.phone ? <span className="phone">{vendor.phone}</span> : 'No phone saved'}
      {canEdit && (
        <>{' '}<button type="button" onClick={() => setEditing(true)} className="linkish">
          {vendor.phone ? 'Change' : 'Add phone'}
        </button></>
      )}
    </p>
  );
}
