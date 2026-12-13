// The daily purchase sheet in the ops look. Same endpoints and rules as the Purchases tab
// (PurchaseSheetTab), plus the owner's "price changes to approve" cards.

import { useMemo, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import { inventoryApi } from '../api/inventory';
import { useUnsavedChanges } from '../hooks/useUnsavedChanges';
import { useAuth } from '../hooks/useAuth';
import { costingKeys } from '../hooks/useCosting';
import { inventoryKeys, useInventoryItems } from '../hooks/useInventory';
import { describeApiError } from '../utils/apiError';
import { isPresence, parseQty } from '../utils/countQuantity';
import { formatTime, localDate } from '../utils/formatDateTime';
import { entryUnit, isPriceJump, lineColumns, parseRupees, pickItems, rupees, showQuantity, trim } from '../utils/purchaseSheet';
import type { DayItemColumns, InventoryItem, Purchase, PurchaseEditEntry, PurchaseItem } from '../types/inventory';
import { useApproveAllPrices, useOverview, usePendingPrices, usePurchaseDay, useReviewPrice } from './api';
import type { PendingPrice, RippleDish } from './api';
import { DayBatches } from './Batches';
import { MorningRunInvoiceCard } from './MorningRunPage';

const NEW_ITEM_UNITS = ['kg', 'L', 'pcs', 'pack', 'bottle'];
const DATE = /^\d{4}-\d{2}-\d{2}$/;

/** A line on its way to the server. The form is already free for the next one. */
interface PendingLine {
  key: number;
  label: string;
  amount: number;
  line: PurchaseItem;
  vendorName: string;
  error?: string;
}

const perUnit = (price: number | string | null | undefined, unit: string) => {
  const { label, factor } = entryUnit(unit);
  return price == null ? null : `${rupees(Number(price) * factor)}/${label}`;
};

const shiftDay = (date: string, days: number) => {
  const d = new Date(`${date}T00:00`);
  d.setDate(d.getDate() + days);
  return localDate(d);
};

export default function DailySheetPage() {
  const queryClient = useQueryClient();
  const { isOwner, branch } = useAuth();
  const [params, setParams] = useSearchParams();
  // Today is the server's (the count night runs to 04:00, so it can be the local yesterday).
  // The no-date response carries it; the same query is today's sheet for admin.
  const todayQuery = usePurchaseDay(undefined);
  const today = todayQuery.data?.business_date ?? localDate();
  // Admin sees today only: a date in the URL is ignored. Today itself sends no date.
  const asked = isOwner ? params.get('date') : null;
  const date = asked && DATE.test(asked) && asked < today ? asked : undefined;
  const setDate = (next: string) => setParams(next && next < today ? { date: next } : {});

  const dayQuery = usePurchaseDay(date);
  const nextKey = useRef(0);
  const day = dayQuery.data;
  const editable = day?.editable ?? !date;
  const { data: itemsResponse } = useInventoryItems({ is_active: true });
  const { data: frequent = [] } = useQuery({
    queryKey: [...inventoryKeys.all, 'purchases', 'frequent'],
    queryFn: inventoryApi.getFrequentPurchases,
  });
  const { data: vendors = [] } = useQuery({ queryKey: [...inventoryKeys.all, 'vendors'], queryFn: inventoryApi.getVendors });
  const items = useMemo(() => itemsResponse?.items ?? [], [itemsResponse]);
  const presenceIds = useMemo(() => new Set(items.filter(isPresence).map(item => item.id)), [items]);
  const brands = useMemo(() => new Map(items.map(item => [item.id, item.brand])), [items]);

  const [query, setQuery] = useState('');
  const [pickerOpen, setPickerOpen] = useState(false);
  const [highlight, setHighlight] = useState(0);
  const [picked, setPicked] = useState<InventoryItem | null>(null);
  const [newItemName, setNewItemName] = useState<string | null>(null);
  const [unitQtyText, setUnitQtyText] = useState('');
  const [rateText, setRateText] = useState('');
  const [countText, setCountText] = useState('');
  const [note, setNote] = useState('');
  // Sticky across rows: one shop, several lines. Shown in the row, so never silent.
  const [vendorText, setVendorText] = useState('');
  const [jump, setJump] = useState<{ previous: number; next: number } | null>(null);
  const [pending, setPending] = useState<PendingLine[]>([]);
  const [error, setError] = useState<string | null>(null);

  // A line still saving or refused counts: leaving would hide that it never saved.
  useUnsavedChanges(!!picked || rateText !== '' || countText !== '' || pending.length > 0);

  const searchRef = useRef<HTMLInputElement>(null);
  const rateRef = useRef<HTMLInputElement>(null);
  const countRef = useRef<HTMLInputElement>(null);
  const noteRef = useRef<HTMLInputElement>(null);
  // One create per new vendor name, even when two lines for it save at once.
  const vendorIds = useRef(new Map<string, Promise<number>>());

  const options = useMemo(() => pickItems(items, query, frequent), [items, query, frequent]);
  const exactMatch = items.some(item => item.name.toLowerCase() === query.trim().toLowerCase());
  const offerNew = query.trim() !== '' && !exactMatch;
  const optionCount = options.length + (offerNew ? 1 : 0);

  const presence = picked ? isPresence(picked) : false;
  const unit = picked ? entryUnit(picked.unit) : null;
  const unitQty = unitQtyText.trim() === '' ? 1 : parseQty(unitQtyText);
  const rate = parseRupees(rateText);
  const count = presence ? 1 : parseQty(countText);
  const draftIn = rate !== null && count !== null ? Math.round(rate * count * 100) / 100 : null;
  const purchases = day?.purchases ?? [];
  const pendingTotal = editable ? pending.reduce((sum, p) => sum + p.amount, 0) : 0;
  const dayTotal = Number(day?.total_amount ?? 0) + pendingTotal;

  // A purchase moves stock, prices, the approval list and costs, so refresh all of them.
  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: inventoryKeys.all });
    queryClient.invalidateQueries({ queryKey: costingKeys.all });
  };

  const choose = (item: InventoryItem) => {
    setPicked(item);
    setQuery(item.name);
    setPickerOpen(false);
    setNewItemName(null);
    setError(null);
    // Unit qty is usually 1 (1 kg, 1 pc) and left blank; the rate is what changes.
    rateRef.current?.focus();
  };

  const addNewItem = async (unitName: string) => {
    if (!newItemName) return;
    try {
      const item = await inventoryApi.quickAddItem(newItemName, unitName);
      refresh();
      choose(item);
    } catch (e) {
      setError(describeApiError(e));
    }
  };

  const reset = () => {
    setPicked(null);
    setQuery('');
    setUnitQtyText('');
    setRateText('');
    setCountText('');
    setNote('');
    setJump(null);
    setError(null);
    searchRef.current?.focus();
  };

  const vendorId = (name: string): Promise<number | null> => {
    if (!name) return Promise.resolve(null);
    const known = vendors.find(v => v.name.toLowerCase() === name.toLowerCase());
    if (known) return Promise.resolve(known.id);
    const key = name.toLowerCase();
    if (!vendorIds.current.has(key)) {
      vendorIds.current.set(key, inventoryApi.createVendor(name).then(made => {
        queryClient.invalidateQueries({ queryKey: [...inventoryKeys.all, 'vendors'] });
        return made.id;
      }));
    }
    const made = vendorIds.current.get(key)!;
    made.catch(() => vendorIds.current.delete(key)); // let a retry try again
    return made;
  };

  /** Save in the background; the row stays on screen until it is in the day's list. */
  const save = async (entry: PendingLine) => {
    setPending(list => [...list.filter(p => p.key !== entry.key), { ...entry, error: undefined }]);
    try {
      await inventoryApi.recordPurchase({ items: [{ ...entry.line, vendor_id: await vendorId(entry.vendorName) }] });
      await queryClient.invalidateQueries({ queryKey: inventoryKeys.all });
      setPending(list => list.filter(p => p.key !== entry.key));
      refresh();
    } catch (e) {
      setPending(list => list.map(p => (p.key === entry.key ? { ...p, error: describeApiError(e) } : p)));
    }
  };

  const submit = (confirmed = false) => {
    if (!picked) {
      setError('Pick what you bought first.');
      searchRef.current?.focus();
      return;
    }
    if (!presence && (unitQty === null || unitQty <= 0)) {
      setError(`Unit quantity should be a number of ${unit!.label}, like 1 or 0.5.`);
      return;
    }
    if (rate === null) {
      setError('What was the rate?');
      rateRef.current?.focus();
      return;
    }
    if (count === null || count <= 0) {
      setError('How many did you buy?');
      countRef.current?.focus();
      return;
    }
    if (draftIn === 0 && !note.trim()) {
      setError('₹0 — say why, e.g. "free from the vendor".');
      noteRef.current?.focus();
      return;
    }
    const quantity = presence ? 1 : unitQty! * count * unit!.factor;
    // Asked here, not after a round trip, so nothing typed next can be lost
    // while waiting. The server's own check still runs on save.
    const next = draftIn! / quantity;
    if (!confirmed && !presence && isPriceJump(picked.current_price, next)) {
      setJump({ previous: Number(picked.current_price), next });
      return;
    }
    save({
      key: ++nextKey.current,
      label: presence ? picked.name : `${picked.name} · ${trim(unitQty!)} ${unit!.label} × ${trim(count)}`,
      amount: draftIn!,
      line: {
        item_id: picked.id,
        quantity,
        total_amount: draftIn,
        pack_count: presence ? undefined : count,
        notes: note.trim() || undefined,
      },
      vendorName: vendorText.trim(),
    });
    reset();
  };

  const onSearchKey = (event: React.KeyboardEvent) => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      setPickerOpen(true);
      setHighlight(h => (h + (event.key === 'ArrowDown' ? 1 : -1) + optionCount) % Math.max(optionCount, 1));
    } else if (event.key === 'Enter') {
      event.preventDefault();
      if (highlight < options.length) {
        if (options[highlight]) choose(options[highlight]);
      } else if (offerNew) {
        setNewItemName(query.trim());
        setPickerOpen(false);
      }
    } else if (event.key === 'Escape') {
      setPickerOpen(false);
    }
  };

  const onEnter = (next: () => void) => (event: React.KeyboardEvent) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      next();
    }
  };

  // The owners' columns belong to the item, so they show once, on its first line.
  const firstLineOf = new Set<number>();
  const seen = new Set<number>();
  for (const purchase of purchases) {
    if (!seen.has(purchase.item_id)) firstLineOf.add(purchase.id);
    seen.add(purchase.item_id);
  }

  const shown = day?.business_date ?? date ?? today;
  const isToday = !date;
  const dateLabel = new Date(`${shown}T00:00`).toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short' });
  const cols = editable ? 11 : 10;

  return (
    <>
      <h1>Daily sheet · {dateLabel}</h1>
      <p className="muted">
        {editable ? 'Unit qty × rate × how many. Stock goes up as each line is added.' : 'A past day: read only.'}
      </p>

      {isOwner && (
        <div className="ops-filters ops-day">
          <button type="button" className="btn ghost" aria-label="Previous day" onClick={() => setDate(shiftDay(shown, -1))}>‹</button>
          <label>
            <span className="sr-only">Day</span>
            <input type="date" value={shown} max={today} onChange={e => e.target.value && setDate(e.target.value)} />
          </label>
          <button type="button" className="btn ghost" aria-label="Next day" disabled={isToday} onClick={() => setDate(shiftDay(shown, 1))}>›</button>
          {!isToday && <button type="button" className="btn ghost" onClick={() => setDate('')}>Today</button>}
        </div>
      )}

      {isOwner && <Approvals />}

      {dayQuery.isError && <p role="alert" className="err">{describeApiError(dayQuery.error)}</p>}

      {editable && branch === 'mk' && <p className="muted">Mary's Kitchen buys nothing itself: stock comes from Lily Cafe on the Transfers page, and shows here as the day's In.</p>}
      {editable && isToday && branch !== 'mk' && <MorningRunInvoiceCard />}
      {editable && branch !== 'mk' && (
        <form className="ops-line" aria-label="New line" onSubmit={e => { e.preventDefault(); submit(); }}>
          <div className="ops-pick item">
            <label>
              <span>Item bought</span>
              <input
                ref={searchRef}
                role="combobox"
                aria-expanded={pickerOpen && optionCount > 0}
                aria-controls="sheet-item-options"
                aria-activedescendant={pickerOpen ? `sheet-option-${highlight}` : undefined}
                autoComplete="off"
                enterKeyHint="next"
                placeholder="What did you buy?"
                value={query}
                onChange={event => {
                  setQuery(event.target.value);
                  setPicked(null);
                  setNewItemName(null);
                  setHighlight(0);
                  setPickerOpen(true);
                  setJump(null);
                }}
                onFocus={() => !picked && setPickerOpen(true)}
                onBlur={() => setTimeout(() => setPickerOpen(false), 150)}
                onKeyDown={onSearchKey}
              />
            </label>
            {pickerOpen && optionCount > 0 && (
              <ul id="sheet-item-options" role="listbox" aria-label="Items">
                {!query.trim() && <li role="presentation" className="muted pad">Bought often</li>}
                {options.map((item, index) => (
                  <li key={item.id} role="presentation">
                    <button
                      type="button" tabIndex={-1} role="option" id={`sheet-option-${index}`} aria-selected={highlight === index}
                      onMouseDown={event => event.preventDefault()} onClick={() => choose(item)}
                    >
                      <span>{item.name}{item.brand ? ` · ${item.brand}` : ''}</span>
                      <span className="muted">{isPresence(item) ? 'yes/no' : entryUnit(item.unit).label}</span>
                    </button>
                  </li>
                ))}
                {offerNew && (
                  <li role="presentation">
                    <button
                      type="button" tabIndex={-1} role="option" id={`sheet-option-${options.length}`} aria-selected={highlight === options.length}
                      onMouseDown={event => event.preventDefault()}
                      onClick={() => { setNewItemName(query.trim()); setPickerOpen(false); }}
                    >
                      + Add “{query.trim()}” as a new item
                    </button>
                  </li>
                )}
              </ul>
            )}
          </div>

          <label>
            <span>Unit qty{unit && !presence ? ` (${unit.label})` : ''}</span>
            <input
              inputMode="decimal" autoComplete="off" disabled={presence} placeholder={presence ? '—' : '1'}
              value={unitQtyText} onChange={event => setUnitQtyText(event.target.value)}
              onKeyDown={onEnter(() => rateRef.current?.focus())}
            />
          </label>
          <label>
            <span>Rate ₹</span>
            <input
              ref={rateRef} inputMode="decimal" enterKeyHint="next" autoComplete="off"
              placeholder={picked?.current_price ? String(Math.round(Number(picked.current_price) * (unit?.factor ?? 1) * (unitQty ?? 1))) : ''}
              value={rateText}
              onChange={event => { setRateText(event.target.value); setJump(null); }}
              onKeyDown={onEnter(() => (presence ? submit() : countRef.current?.focus()))}
            />
          </label>
          <label>
            <span>Purchased</span>
            <input
              ref={countRef} inputMode="decimal" enterKeyHint="done" autoComplete="off" disabled={presence} placeholder={presence ? '1' : ''}
              value={countText}
              onChange={event => { setCountText(event.target.value); setJump(null); }}
              onKeyDown={onEnter(() => submit())}
            />
          </label>
          <label>
            <span>Vendor (optional)</span>
            {/* No datalist: its popup swallows Enter, so the line wouldn't save. */}
            <input autoComplete="off" value={vendorText} onChange={event => setVendorText(event.target.value)} onKeyDown={onEnter(() => submit())} />
          </label>
          <div className="ops-in" aria-live="polite"><span>In</span><b>{draftIn === null ? '—' : rupees(draftIn)}</b></div>
          <button type="submit" className="btn add" disabled={!!jump}>Add line</button>

          {newItemName && (
            <div className="wide">
              <p><b>{newItemName}</b> is new. What unit is it bought in? The owner sets the rest later.</p>
              <div className="chips" role="group" aria-label="Unit for the new item">
                {NEW_ITEM_UNITS.map(u => <button key={u} type="button" className="chip" onClick={() => addNewItem(u)}>{u}</button>)}
              </div>
            </div>
          )}
          {vendors.length > 0 && (
            <div className="wide chips" role="group" aria-label="Known vendors">
              {vendors.map(v => {
                const on = vendorText.trim().toLowerCase() === v.name.toLowerCase();
                return (
                  <button key={v.id} type="button" className={`chip${on ? ' on' : ''}`} aria-pressed={on} onClick={() => setVendorText(on ? '' : v.name)}>
                    {v.name}
                  </button>
                );
              })}
            </div>
          )}
          {draftIn === 0 && (
            <input
              ref={noteRef} className="wide" aria-label="Why was it free?" placeholder="Why ₹0? e.g. free from the vendor"
              value={note} onChange={event => setNote(event.target.value)} onKeyDown={onEnter(() => submit())}
            />
          )}
          {picked && !presence && perUnit(picked.current_price, picked.unit) && (
            <p className="wide muted">Last paid {perUnit(picked.current_price, picked.unit)}</p>
          )}
          {error && <p role="alert" className="wide err">{error}</p>}
          {jump && (
            <div role="alertdialog" aria-labelledby="sheet-jump" className="wide ops-jump">
              <p id="sheet-jump">
                {picked?.name} was {perUnit(jump.previous, picked!.unit)}, this is <b>{perUnit(jump.next, picked!.unit)}</b>. Is that right?
              </p>
              <button type="button" autoFocus className="btn" onClick={() => submit(true)}>Yes, add it</button>{' '}
              <button type="button" className="btn ghost" onClick={() => { setJump(null); rateRef.current?.select(); }}>Fix it</button>
            </div>
          )}
        </form>
      )}

      <p className="ops-spent">{isToday ? 'Spent today' : `Spent on ${dateLabel}`} <b>{rupees(dayTotal)}</b></p>

      <div className="ops-wrap">
        <table className="ops-t ops-sheet">
          <thead>
            <tr>
              <th>Item</th><th>Brand</th><th className="n">Unit qty</th><th className="n">Rate ₹</th><th className="n">Purchased</th>
              <th className="n">In ₹</th>
              <th className="n" title="From the day's sales × recipes, plus batches made">Out (used)</th>
              <th className="n" title="What should be left: start of day + bought − used">Remaining</th>
              <th className="n" title="Tonight's count for this item">Day-end</th>
              <th className="n" title="Remaining − day-end">Wastage</th>
              {editable && <th><span className="sr-only">Remove</span></th>}
            </tr>
          </thead>
          <tbody>
            {dayQuery.isLoading && <tr><td colSpan={cols} className="muted">Loading…</td></tr>}
            {day && purchases.length === 0 && pending.length === 0 && (
              <tr><td colSpan={cols} className="muted">{editable ? 'Nothing bought yet today. Add the first line above.' : 'Nothing was logged this day.'}</td></tr>
            )}
            {purchases.map(purchase => (
              <SheetRow
                key={purchase.id}
                purchase={purchase}
                brand={brands.get(purchase.item_id)}
                presence={presenceIds.has(purchase.item_id)}
                columns={firstLineOf.has(purchase.id) ? day?.items[purchase.item_id] : undefined}
                editable={editable}
                cols={cols}
                onSaved={refresh}
              />
            ))}
            {editable && pending.map(entry => (
              <tr key={entry.key}>
                <td>
                  <span>{entry.label}</span>
                  {entry.error
                    ? <span role="alert" className="err">Not saved: {entry.error}</span>
                    : <span className="src">Saving…</span>}
                </td>
                <td colSpan={4}>
                  {entry.error && (
                    <>
                      <button type="button" className="btn ghost" onClick={() => save(entry)}>Retry</button>{' '}
                      <button type="button" className="btn ghost" onClick={() => setPending(list => list.filter(p => p.key !== entry.key))}>Drop</button>
                    </>
                  )}
                </td>
                <td className="n">{rupees(entry.amount)}</td>
                <td colSpan={5} />
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="tot">
              <td colSpan={5}>
                {isToday ? 'Spent today' : `Spent on ${dateLabel}`}
                {!!day?.unpriced && <span className="err">{day.unpriced} line{day.unpriced > 1 ? 's' : ''} with no amount</span>}
              </td>
              <td className="n" aria-live="polite">{rupees(dayTotal)}</td>
              <td colSpan={editable ? 5 : 4} />
            </tr>
          </tfoot>
        </table>
      </div>

      <DayBatches date={date} editable={editable} />
      {!!day?.edit_history.length && <EditHistory entries={day.edit_history} />}
    </>
  );
}

// ---------- Edit history ----------

const EDIT_LABELS = { quantity: 'Quantity', total_amount: 'Amount', pack_count: 'Packs', vendor_name: 'Vendor', notes: 'Note' } as const;

/** The day's edits and removals, oldest first: what changed (old → new), who, when, why. */
function EditHistory({ entries }: { entries: PurchaseEditEntry[] }) {
  const show = (entry: PurchaseEditEntry, field: keyof typeof EDIT_LABELS, value: string | null) => {
    if (value == null || value === '') return '—';
    if (field === 'total_amount') return rupees(Number(value));
    if (field === 'quantity') {
      const { label, factor } = entryUnit(entry.unit);
      return `${trim(Number(value) / factor)} ${label}`;
    }
    return field === 'pack_count' ? trim(Number(value)) : value;
  };
  return (
    <section className="ops-edits" aria-labelledby="edits-h">
      <h2 id="edits-h">Edit history</h2>
      <ul>
        {entries.map(entry => (
          <li key={entry.id}>
            <p>
              <b>{entry.item_name}</b> {entry.action === 'delete' ? 'removed' : 'edited'}
              <span className="muted"> · {entry.actor} · {formatTime(entry.created_at)}</span>
            </p>
            {entry.action === 'edit' ? (
              <p>
                {(Object.keys(entry.changes) as (keyof typeof EDIT_LABELS)[]).map((field, i) => {
                  const [from, to] = entry.changes[field]!;
                  return (
                    <span key={field}>
                      {i > 0 && ', '}{EDIT_LABELS[field]} {show(entry, field, from)} → <b>{show(entry, field, to)}</b>
                    </span>
                  );
                })}
              </p>
            ) : (
              <p className="muted">
                Was {show(entry, 'quantity', entry.changes.quantity?.[0] ?? null)}
                {entry.changes.total_amount && <> for {show(entry, 'total_amount', entry.changes.total_amount[0])}</>}
              </p>
            )}
            <p className="why">Why: {entry.reason}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}

// ---------- Price approvals (owner) ----------

const money = (n: number) => `₹${(Math.round(Math.abs(n) * 100) / 100).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;
const signed = (n: number) => `${n < 0 ? '−' : '+'}${money(n)}`;

function Approvals() {
  const pending = usePendingPrices(true);
  const overview = useOverview(true);
  const approveAll = useApproveAllPrices();
  const review = useReviewPrice();
  const busy = review.isPending || approveAll.isPending;
  // The ripple names the dishes; their margin target comes with the costing overview.
  const targets = useMemo(
    () => new Map((overview.data?.rows ?? []).filter(r => r.costing_id != null).map(r => [r.costing_id, r.target_margin_percent])),
    [overview.data],
  );

  if (pending.isError) return <p role="alert" className="err">{describeApiError(pending.error)}</p>;
  const list = pending.data ?? [];
  if (list.length === 0) return null;

  return (
    <section className="ops-approve" aria-labelledby="approve-h">
      <h2 id="approve-h">Price changes to approve ({list.length})</h2>
      {list.map(p => (
        <ApprovalCard
          key={p.purchase_id} p={p} targets={targets} busy={busy}
          onReview={action => review.mutate({ purchaseId: p.purchase_id, action })}
        />
      ))}
      <button type="button" className="btn" disabled={busy} onClick={() => approveAll.mutate(list.map(p => p.purchase_id))}>
        Approve all ({list.length})
      </button>
      {review.isError && <p role="alert" className="err">{describeApiError(review.error)}</p>}
      {approveAll.isError && <p role="alert" className="err">{describeApiError(approveAll.error)}</p>}
    </section>
  );
}

function ApprovalCard({ p, targets, busy, onReview }: {
  p: PendingPrice;
  targets: Map<number | null, number | string | null>;
  busy: boolean;
  onReview: (action: 'approve' | 'reject') => void;
}) {
  const { label, factor } = entryUnit(p.unit);
  const per = (v: number | string | null) => (v == null ? '—' : money(Number(v) * factor));
  const change = p.change == null ? null : Number(p.change);
  const dishes = p.ripple?.affected_dishes ?? [];
  const move = (d: RippleDish) => Number(d.cost_after) - Number(d.cost_before);
  const up = dishes.filter(d => move(d) > 0).map(move);
  const down = dishes.filter(d => move(d) < 0).map(move);
  const range = (deltas: number[]) => {
    const lo = Math.min(...deltas.map(Math.abs));
    const hi = Math.max(...deltas.map(Math.abs));
    return lo === hi ? `${money(lo)} a portion` : `${money(lo)} to ${money(hi)} a portion`;
  };
  const dishesText = (n: number) => `${n} dish${n === 1 ? '' : 'es'} cost${n === 1 ? 's' : ''}`;

  return (
    <div className="chg">
      <div className="top">
        <span>
          <b>{p.item_name}{p.brand ? ` · ${p.brand}` : ''}</b>{' '}
          {p.is_new_item
            ? <>new · {per(p.new_price)} / {label}</>
            : <>{per(p.old_price)} → {per(p.new_price)} / {label}</>}{' '}
          {p.is_new_item
            ? <span className="pill">new</span>
            : change != null && <span className={`pill ${change > 0.1 ? 'bad' : 'warn'}`}>{change < 0 ? '−' : '+'}{Math.abs(Math.round(change * 100))}%</span>}
        </span>
        <span className="muted">bought by {p.recorded_by} · {showQuantity(p.quantity, p.unit)}</span>
      </div>
      <ul>
        {p.superseded ? <li>A newer approved price is in use; approving won&apos;t change it</li> : <>
        {up.length > 0 && <li>{dishesText(up.length)} more, {range(up)}</li>}
        {down.length > 0 && <li>{dishesText(down.length)} less, {range(down)}</li>}
        {dishes.filter(d => d.crosses_below_target).map(d => {
          const target = targets.get(d.costing_id);
          return (
            <li key={d.costing_id}>
              <b>{d.menu_item_name}</b> drops to {d.margin_after == null ? '?' : `${Math.round(Number(d.margin_after))}%`}, below the{' '}
              {target == null ? '' : `${Math.round(Number(target))}% `}target
            </li>
          );
        })}
        {(p.ripple?.made_items ?? []).map(m => {
          const k = dishes.filter(d => d.via.includes(m.name)).length;
          return (
            <li key={m.item_id}>
              Also through <b>{m.name}</b>: {signed(Number(m.cost_after) - Number(m.cost_before))} per {m.unit} → {k} dish{k === 1 ? '' : 'es'}
            </li>
          );
        })}
        {dishes.length === 0 && <li>{p.is_new_item ? 'Not in any recipe yet' : 'No recipe uses it yet'}</li>}
        </>}
      </ul>
      <div className="acts">
        <button type="button" className="btn" disabled={busy} onClick={() => onReview('approve')}>Approve</button>
        <button type="button" className="btn ghost" disabled={busy} onClick={() => onReview('reject')}>Not this time</button>
      </div>
    </div>
  );
}

// ---------- Rows ----------

type Draft = { unitQty?: number; rate?: number; count?: number };
const DRAFT_LABELS: Record<keyof Draft, string> = { unitQty: 'Unit qty', rate: 'Rate', count: 'Purchased' };

/**
 * One saved line. On an editable day the staff cells are inputs; a changed
 * cell is held as a draft until a reason is typed in the line below it and
 * saved (several cells can change under one reason). Removing asks for a
 * reason the same way. The day-end cell writes tonight's count, no reason.
 */
function SheetRow({ purchase, brand, presence, columns, editable, cols, onSaved }: {
  purchase: Purchase;
  brand?: string | null;
  presence: boolean;
  /** The owners' columns, on the item's first line of the day only. */
  columns?: DayItemColumns;
  editable: boolean;
  cols: number;
  onSaved: () => void;
}) {
  const { unitQty, rate, count } = lineColumns(purchase.quantity, purchase.total_amount, purchase.pack_count, purchase.unit);
  // Stock received from Lily: its quantity is confirmed on the Transfers page, not here.
  const transfer = purchase.transaction_type === 'TRANSFER';
  const lineEditable = editable && !transfer;
  const { label, factor } = entryUnit(purchase.unit);
  const [error, setError] = useState<string | null>(null);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  useUnsavedChanges(draft != null || (confirmRemove && reason.trim() !== ''));
  const saved: Draft = { unitQty, rate: rate ?? undefined, count };

  /** `reasoned`: the held edit or removal was saved, so its reason line closes (a day-end save leaves it open). */
  const run = async (action: () => Promise<unknown>, reasoned = false) => {
    try {
      setError(null);
      setBusy(true);
      await action();
      if (reasoned) {
        setDraft(null);
        setConfirmRemove(false);
        setReason('');
      }
      onSaved();
    } catch (e) {
      setError(describeApiError(e));
    } finally {
      setBusy(false);
    }
  };

  const cancel = () => {
    setDraft(null);
    setConfirmRemove(false);
    setReason('');
    setError(null);
  };

  /** Hold a changed cell until a reason is given; back to the saved value drops it. */
  const hold = (field: keyof Draft, n: number) => {
    setConfirmRemove(false);
    setDraft(d => {
      const next = { ...d, [field]: n };
      if (n === saved[field]) delete next[field];
      return Object.keys(next).length ? next : null;
    });
  };

  /** Re-save the line from its three staff columns, drafts over saved values. */
  const saveDraft = () => {
    const u = draft?.unitQty ?? unitQty;
    const r = draft?.rate ?? rate ?? 0;
    const c = draft?.count ?? count;
    run(() => inventoryApi.editPurchase(purchase.id, reason.trim(), {
      total_amount: Math.round(r * c * 100) / 100,
      ...(presence ? {} : { quantity: u * c * factor }),
      // Only when it means something, so the edit history doesn't read "Packs — → 1".
      ...(presence || (purchase.pack_count == null && draft?.count === undefined) ? {} : { pack_count: c }),
    }), true);
  };

  const numberCell = (field: keyof Draft, ariaLabel: string, positive: boolean, disabled = false) => {
    const value = disabled ? null : draft?.[field] ?? saved[field] ?? null;
    return lineEditable && !disabled
      ? <CellInput value={value} ariaLabel={`${purchase.item_name} ${ariaLabel}`} onCommit={n => (!positive || n > 0) && hold(field, n)} />
      : (value == null ? '—' : trim(value));
  };
  const asking = draft != null || confirmRemove;
  const submit = () => {
    if (!reason.trim() || busy) return;
    if (draft) saveDraft();
    else run(() => inventoryApi.deletePurchase(purchase.id, reason.trim()), true);
  };

  const stock = (value: number | string | null | undefined, empty: string) =>
    value == null ? <span className="muted">{empty}</span> : `${trim(Number(value) / factor)} ${label}`;

  return (
    <>
    <tr className={asking ? 'asking' : undefined}>
      <td>
        <b>{purchase.item_name}</b>
        {purchase.price_status === 'pending' && <> <span className="pill warn">awaiting approval</span></>}
        {transfer && <> <span className="pill">from Lily Cafe</span></>}
        {(purchase.vendor_name || purchase.notes) && <span className="src">{[purchase.vendor_name, purchase.notes].filter(Boolean).join(' · ')}</span>}
        {error && !asking && <span role="alert" className="err">{error}</span>}
      </td>
      <td>{brand ?? ''}</td>
      <td className="n">
        {numberCell('unitQty', 'unit quantity', true, presence)}
        {!presence && <span className="muted"> {label}</span>}
      </td>
      <td className="n">{numberCell('rate', 'rate', false)}</td>
      <td className="n">{numberCell('count', 'purchased', true, presence)}</td>
      <td className="n">{purchase.total_amount == null ? '—' : rupees(purchase.total_amount)}</td>
      {columns ? (
        <>
          <td className="n">{stock(columns.used, 'needs recipe')}</td>
          <td className="n">{stock(columns.remaining, '—')}</td>
          <td className="n">
            {editable ? (
              <>
                <CellInput
                  value={columns.day_end == null ? null : Number(columns.day_end) / factor}
                  placeholder="count"
                  ariaLabel={`${purchase.item_name} day-end count, in ${label}`}
                  onCommit={n => run(() => inventoryApi.setDayEnd(purchase.item_id, n * factor))}
                />
                <span className="muted"> {label}</span>
              </>
            ) : stock(columns.day_end, 'not counted')}
          </td>
          <td className={`n${columns.wastage != null && Number(columns.wastage) > 0 ? ' up' : ''}`}>{stock(columns.wastage, '—')}</td>
        </>
      ) : (
        <td colSpan={4} className="muted">same item ↑</td>
      )}
      {editable && (
        <td>
          {lineEditable && <button
            type="button" className="icon-btn" aria-label={`Remove ${purchase.item_name}`}
            onClick={() => { setDraft(null); setConfirmRemove(true); }}
          >✕</button>}
        </td>
      )}
    </tr>
    {editable && asking && (
      <tr className="sheet-why">
        <td colSpan={cols}>
          <div className="why-box">
          <span className="what">
            {draft
              ? (Object.keys(draft) as (keyof Draft)[]).map(f => `${DRAFT_LABELS[f]} ${saved[f] == null ? '—' : trim(saved[f]!)} → ${trim(draft[f]!)}`).join(', ')
              : `Remove ${purchase.item_name}`}
          </span>
          <input
            autoFocus
            aria-label={`Why ${draft ? 'change' : 'remove'} ${purchase.item_name}?`}
            placeholder={draft ? 'Why? e.g. typed the wrong rate' : 'Why? e.g. logged twice'}
            maxLength={300}
            value={reason}
            onChange={event => setReason(event.target.value)}
            onKeyDown={event => {
              if (event.key === 'Enter') submit();
              if (event.key === 'Escape') cancel();
            }}
          />
          <button type="button" className="btn" disabled={!reason.trim() || busy} onClick={submit}>
            {draft ? 'Save' : 'Remove'}
          </button>
          <button type="button" className="btn ghost" onClick={cancel}>{draft ? 'Cancel' : 'Keep'}</button>
          {error && <span role="alert" className="err">{error}</span>}
          </div>
        </td>
      </tr>
    )}
    </>
  );
}

/** A number cell that saves on Enter or when you leave it, only if it changed. Escape undoes. */
function CellInput({ value, ariaLabel, onCommit, placeholder }: {
  value: number | null;
  ariaLabel: string;
  onCommit: (n: number) => void;
  placeholder?: string;
}) {
  const shown = value == null ? '' : trim(value);
  const [text, setText] = useState<string | null>(null);
  const cancel = useRef(false);
  const commit = () => {
    if (text === null) return;
    const n = cancel.current ? null : parseQty(text.replace(/[₹,]/g, ''));
    cancel.current = false;
    setText(null);
    if (n !== null && n >= 0 && trim(n) !== shown) onCommit(n);
  };
  return (
    <input
      className="sheet-cell"
      inputMode="decimal"
      aria-label={ariaLabel}
      placeholder={placeholder}
      value={text ?? shown}
      onFocus={event => {
        setText(shown);
        event.currentTarget.select();
      }}
      onChange={event => setText(event.target.value)}
      onBlur={commit}
      onKeyDown={event => {
        if (event.key === 'Enter') event.currentTarget.blur();
        if (event.key === 'Escape') {
          cancel.current = true;
          event.currentTarget.blur();
        }
      }}
    />
  );
}
