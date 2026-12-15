// The ops inventory page: stock as plain numbers, grouped by category, with the nightly count on the side.

import { useMemo, useState, type CSSProperties } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { CaretDown, X } from '@phosphor-icons/react';
import { inventoryApi } from '../api/inventory';
import { useAuth } from '../hooks/useAuth';
import { useInventoryItems } from '../hooks/useInventory';
import { describeApiError } from '../utils/apiError';
import { rupees } from '../utils/costing';
import { formatQty, haveIt, isPresence } from '../utils/countQuantity';
import { clearCountDraft, loadCountDraft } from '../utils/countDraft';
import { localDate } from '../utils/formatDateTime';
import type { CountSummary, InventoryItem } from '../types/inventory';
import { usePurchaseDay } from './api';
import OpsConfirm from './OpsConfirm';
import { editText, itemPrice } from './packPrice';
import { MrpCell, PriceText } from './PriceText';

type Filter = 'all' | 'low' | 'made';
const MADE = 'Made in the kitchen';
const NIGHTS = 7;

const stockText = (item: InventoryItem) =>
  isPresence(item) ? (haveIt(item.current_quantity) === 'out' ? 'Out' : 'Have it') : `${formatQty(item.current_quantity)} ${item.unit}`;
const alertText = (item: InventoryItem) => (isPresence(item) ? '—' : `${formatQty(item.min_threshold)} ${item.unit}`);

/** Each category's accent, cycling through the six chart colours; read as --cat by ops.css. */
const catColour = (i: number) => ({ '--cat': `var(--color-chart-${(i % 6) + 1})` }) as CSSProperties;

const noPrice = (item: InventoryItem) => (item.has_recipe ? 'from recipe' : '—');

/** Stock × price; both are per the item's own unit. */
const valueOf = (item: InventoryItem): number | null =>
  item.current_price == null || isPresence(item) ? null : Math.round(Number(item.current_quantity) * Number(item.current_price));

const nightLabel = (date: string) =>
  new Date(`${date}T00:00`).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' });

const dayDiff = (from: string, to: string) => Math.round((Date.parse(`${to}T00:00Z`) - Date.parse(`${from}T00:00Z`)) / 864e5);

/** The last seven nights ending on `today`, newest first; a night with no count says so. */
function lastNights(counts: CountSummary[], today: string) {
  const byDate = new Map<string, CountSummary>();
  for (const count of counts) if (!byDate.has(count.business_date)) byDate.set(count.business_date, count); // newest first
  return Array.from({ length: NIGHTS }, (_, i) => {
    const d = new Date(`${today}T00:00`);
    d.setDate(d.getDate() - i);
    const date = localDate(d);
    return { date, count: byDate.get(date) };
  });
}

function countedText(item: InventoryItem, today: string): string {
  if (!item.last_counted) return 'never';
  const days = dayDiff(item.last_counted, today);
  return days <= 0 ? 'today' : days === 1 ? 'yesterday' : `${days} days ago`;
}

export default function OpsInventoryPage() {
  const { isOwner, branch } = useAuth();
  const branchShort = branch === 'mk' ? "Mary's" : 'Lily';
  const items = useInventoryItems({ is_active: true });
  const counts = useQuery({ queryKey: ['inventory', 'counts', 'recent', 'ops'], queryFn: () => inventoryApi.getCounts(20) });
  // The server's business date (the count night runs to 04:00); local while it loads.
  const today = usePurchaseDay(undefined).data?.business_date ?? localDate();
  const [draft, setDraft] = useState(() => {
    const d = loadCountDraft();
    return d && Object.keys(d.counts).length > 0 ? d : null;
  });
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  const [showNights, setShowNights] = useState(false);
  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState<Filter>('all');

  const all = items.data?.items;
  const lowCount = all?.filter(i => i.is_low_stock).length ?? 0;
  const madeCount = all?.filter(i => i.has_recipe).length ?? 0;
  const totalValue = useMemo(() => (all ?? []).reduce((sum, i) => sum + (valueOf(i) ?? 0), 0), [all]);

  const groups = useMemo(() => {
    const needle = search.trim().toLowerCase();
    const shown = (all ?? []).filter(i =>
      (filter === 'all' || (filter === 'low' && i.is_low_stock) || (filter === 'made' && i.has_recipe))
      && (i.name.toLowerCase().includes(needle) || (i.brand ?? '').toLowerCase().includes(needle)));
    const byName = new Map<string, InventoryItem[]>();
    for (const item of shown) {
      const key = item.has_recipe ? MADE : item.category_name ?? 'Uncategorised';
      byName.set(key, [...(byName.get(key) ?? []), item]);
    }
    // Made items last, as in the mockup; the rest keep the order the server sorted them in.
    return [...byName.entries()].sort(([a], [b]) => Number(a === MADE) - Number(b === MADE));
  }, [all, search, filter]);

  if (items.isError) {
    return (
      <div className="ops-inv-error" role="alert">
        <p className="err">{describeApiError(items.error)}</p>
        <button type="button" className="btn ghost" onClick={() => items.refetch()}>Retry</button>
      </div>
    );
  }
  if (!all) return <p className="muted">Loading…</p>;

  const nights = lastNights(counts.data ?? [], today);
  const tonight = nights[0]?.count;
  const tonightSummary = counts.isPending
    ? 'Checking…'
    : tonight
      ? `Tonight · ${tonight.items_checked}/${tonight.items_total}`
      : 'Not counted tonight';
  const FILTERS: { id: Filter; label: string }[] = [
    { id: 'all', label: 'All' }, { id: 'low', label: `Low (${lowCount})` }, { id: 'made', label: `Made here (${madeCount})` },
  ];

  return (
    <>
      <header className="ops-inv-head">
        <div>
          <h1>Inventory</h1>
          <p className="muted ops-inv-summary">{all.length} items · stock value <span className="n">{rupees(totalValue)}</span></p>
        </div>
        {isOwner && <Link to="/admin/ops/setup" className="btn ghost ops-link-btn ops-inv-edit-all">Edit all</Link>}
      </header>
      <div className="ops-inv">
        <aside className="ops-inv-side">
          <div className="ops-inv-side-head">
            <h2>Daily count</h2>
            <span className={`ops-inv-tonight${tonight ? ' done' : ''}`}>{tonightSummary}</span>
          </div>
          <Link to="/admin/ops/count" className="btn ops-link-btn">
            {isOwner
              ? (draft ? `Continue ${branchShort}'s count` : `Start ${branchShort}'s count`)
              : (draft ? "Continue tonight's count" : "Start tonight's count")}
          </Link>
          {draft && (
            <div className="ops-inv-draft">
              <p className="muted">
                {Object.keys(draft.counts).length} counted on this phone · started{' '}
                {new Date(draft.startedAt).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}
              </p>
              <button type="button" className="text-btn bad" onClick={() => setConfirmDiscard(true)}>Discard</button>
              <OpsConfirm
                open={confirmDiscard}
                title={isOwner ? `Discard ${branchShort}'s count?` : "Discard tonight's count?"}
                message={Object.keys(draft.counts).length === 1
                  ? 'The 1 entry on this phone will be lost. Nothing saved changes.'
                  : `The ${Object.keys(draft.counts).length} entries on this phone will be lost. Nothing saved changes.`}
                confirmText="Discard count"
                cancelText="Keep it"
                onClose={() => setConfirmDiscard(false)}
                onConfirm={() => { clearCountDraft(); setDraft(null); setConfirmDiscard(false); }}
              />
            </div>
          )}
          <button
            type="button"
            className="ops-nights-toggle"
            aria-expanded={showNights}
            aria-controls="ops-nights-panel"
            onClick={() => setShowNights(s => !s)}
          >
            <span>Last {NIGHTS} nights</span>
            <CaretDown size={18} weight="bold" aria-hidden="true" className={showNights ? 'open' : undefined} />
          </button>
          <div id="ops-nights-panel" className={`ops-nights-wrap${showNights ? ' open' : ''}`}>
            <table className="ops-nights">
              <caption className="sr-only">Last {NIGHTS} nights</caption>
              <tbody>
                {nights.map(({ date, count }) => (
                  <tr key={date}>
                    <td>{nightLabel(date)}</td>
                    {count
                      ? <><td>{count.counted_by}</td><td className="n">{count.items_checked} / {count.items_total}</td></>
                      : <td colSpan={2} className="muted">no count</td>}
                  </tr>
                ))}
              </tbody>
            </table>
            {counts.isError && (
              <div className="ops-inv-error">
                <p className="err">{describeApiError(counts.error)}</p>
                <button type="button" className="text-btn" onClick={() => counts.refetch()}>Retry</button>
              </div>
            )}
          </div>
        </aside>
        <div className="ops-inv-main">
          <div className="ops-filters">
            <div className="ops-search-wrap grow">
              <input
                type="search" className="ops-search-in" placeholder="Search items or brands" aria-label="Search items"
                enterKeyHint="search" autoCorrect="off" autoCapitalize="none"
                value={search} onChange={e => setSearch(e.target.value)}
              />
              {search && (
                <button
                  type="button"
                  className="ops-search-clear"
                  aria-label="Clear search"
                  onClick={() => setSearch('')}
                >
                  <X size={18} weight="bold" aria-hidden="true" />
                </button>
              )}
            </div>
            <div className="chips" role="group" aria-label="Filter">
              {FILTERS.map(f => (
                <button key={f.id} type="button" className={`chip${filter === f.id ? ' on' : ''}`} aria-pressed={filter === f.id} onClick={() => setFilter(f.id)}>
                  {f.label}
                </button>
              ))}
            </div>
          </div>
          {groups.length > 1 && (
            <nav className="ops-cat-jump" aria-label="Jump to category">
              {groups.map(([group, rows], i) => (
                <button
                  key={group} type="button" className="ops-cat-chip" style={catColour(i)}
                  onClick={() => document.getElementById(`cat-${i}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
                >
                  {group} <span className="cat-count">{rows.length}</span>
                </button>
              ))}
            </nav>
          )}
          <div className="ops-wrap">
            <table className="ops-t ops-inv-t">
              <thead>
                <tr>
                  <th>Item</th><th>Brand</th><th className="n">In stock</th><th className="n">Alert below</th>
                  <th className="n">Price</th><th className="n">MRP</th><th className="n">Value</th><th>Counted</th>
                </tr>
              </thead>
              {groups.map(([group, rows], i) => (
                <tbody key={group} style={catColour(i)}>
                  <tr className="cat">
                    <th colSpan={8} scope="colgroup" id={`cat-${i}`}>
                      <span className="cat-head">
                        <span>{group}</span>
                        <span className="cat-count">{rows.length}</span>
                      </span>
                    </th>
                  </tr>
                  {rows.map(item => {
                    const value = valueOf(item);
                    const price = itemPrice(item);
                    const presence = isPresence(item);
                    const priceSub = price ? (price.rate ? `${price.typed} (${price.rate})` : price.typed) : noPrice(item);
                    const mrpHidden = item.has_recipe || presence || (!isOwner && !item.mrp);
                    return (
                      <tr key={item.id} className={`row${item.is_low_stock ? ' row-low' : ''}`}>
                        <td className="name">
                          <span className="name-line">
                            {item.name}{item.has_recipe && <> <span className="pill made">made</span></>}
                          </span>
                          <span className="sub">{[item.brand, priceSub].filter(Boolean).join(' · ')}</span>
                        </td>
                        <td className="brand">{item.brand ?? ''}</td>
                        <td className="n stock">{item.is_low_stock ? <span className="pill bad">{stockText(item)}</span> : stockText(item)}</td>
                        <td className={`n alert${presence ? ' none' : ''}`}>{alertText(item)}</td>
                        <td className="n price"><PriceText shown={price} empty={noPrice(item)} /></td>
                        {item.has_recipe || presence ? <td className="n mrp none">—</td> : (
                          <td className={`n mrp${mrpHidden ? ' none' : ''}${isOwner ? ' editable' : ''}`}>
                            <MrpCell key={`${item.id}:${editText(item.mrp, item.unit)}`} item={item} editable={isOwner} tapToEditMobile />
                          </td>
                        )}
                        <td className={`n val${value == null ? ' none' : ''}`}>{value == null ? '' : rupees(value)}</td>
                        <td className="counted muted">{countedText(item, today)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              ))}
              {groups.length === 0 && (
                <tbody>
                  <tr className="empty-row">
                    <td colSpan={8} className="muted">
                      {all.length === 0 ? 'No items yet.' : (
                        <span className="ops-empty-filter">
                          Nothing matches.
                          <button type="button" className="text-btn" onClick={() => { setSearch(''); setFilter('all'); }}>
                            Clear filters
                          </button>
                        </span>
                      )}
                    </td>
                  </tr>
                </tbody>
              )}
            </table>
          </div>
        </div>
      </div>
    </>
  );
}
