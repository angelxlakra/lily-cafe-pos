/**
 * Morning Market Run:
 * - Night before (Owner): plan Mary's Kitchen + Lily Cafe split for tomorrow (or today).
 * - Morning on phone (Manager): quantity-only checklist along Market -> Mary's -> Lily.
 * - Mary's Kitchen admin: sees Mary's expected drops and links to Transfers to confirm.
 * Itemized invoice pricing happens on Today's Daily Sheet (see MorningRunInvoiceCard).
 */

import { okToLeave, useUnsavedChanges, useWarnIfEdited } from '../hooks/useUnsavedChanges';
import { useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { CaretDown, Check, Copy, Plus, Trash } from '@phosphor-icons/react';
import LoadingSpinner from '../components/LoadingSpinner';
import { useAuth } from '../hooks/useAuth';
import { useInventoryItems } from '../hooks/useInventory';
import { describeApiError } from '../utils/apiError';
import { rupees } from '../utils/costing';
import { trim } from '../utils/purchaseSheet';
import { toast } from '../utils/toast';
import {
  type MarketRunLine,
  type PlanLinePayload,
  isFixedPrice,
  useAddMarketRunLine,
  useDeliverToLily,
  useDropAtMarys,
  useMarketRun,
  usePriceRunLine,
  useSaveMarketRunPlan,
} from './marketRunApi';

const num = (v: number | string | null | undefined) => (v == null || v === '' ? 0 : Number(v));

/** One-time 350ms stroke-drawn checkmark (matches Lily Cafe's design system draw rule). */
function TickMark() {
  return (
    <svg className="mr-tick" viewBox="0 0 16 16" width="15" height="15" fill="none" aria-hidden="true">
      <path
        d="M3.2 8.4L6.4 11.6L12.8 4.8"
        stroke="currentColor"
        strokeWidth="2.2"
        strokeLinecap="round"
        strokeLinejoin="round"
        pathLength={1}
      />
    </svg>
  );
}

function formatDayLabel(iso: string) {
  return new Date(`${iso}T00:00`).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' });
}

interface DraftPlanRow {
  item_id: number;
  name: string;
  unit: string;
  marys: string;
  lily: string;
  is_fixed_price: boolean;
  note: string;
  locked: boolean;
}

export default function MorningRunPage() {
  const { isOwner, branch } = useAuth();
  const marysBranch = branch === 'mk';
  const [params] = useSearchParams(); // Vendor orders links straight to the day it filled
  const [pickedDate, setPickedDate] = useState<string | undefined>(params.get('day') ?? undefined);
  const query = useMarketRun(pickedDate);
  const itemsQuery = useInventoryItems({ is_active: true });

  const [mode, setMode] = useState<'run' | 'plan'>('run');
  const [copied, setCopied] = useState(false);

  const data = query.data;
  const run = data?.run ?? null;
  const activeDate = pickedDate ?? data?.today;
  const isTomorrow = Boolean(data && activeDate === data.tomorrow);

  const copyWhatsApp = async () => {
    if (!run || run.lines.length === 0) return;
    const header = `Morning market run (${formatDayLabel(run.run_date)})`;
    const body = run.lines.map(ln => {
      const m = num(ln.actual_marys_qty ?? ln.planned_marys_qty);
      const l = num(ln.actual_lily_qty ?? ln.planned_lily_qty);
      const tot = m + l;
      const split = m > 0 && l > 0 ? ` (Mary's ${trim(m)}, Lily ${trim(l)})` : m > 0 ? " (Mary's)" : ' (Lily)';
      return `• ${ln.name}: ${trim(tot)} ${ln.unit}${split}${ln.note ? ` — ${ln.note}` : ''}`;
    });
    try {
      await navigator.clipboard.writeText([header, ...body].join('\n'));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      // Clipboard unavailable in insecure context.
    }
  };

  if (query.isLoading && !data) {
    return <p className="muted"><LoadingSpinner /> Loading…</p>;
  }
  if (query.isError && !data) {
    return (
      <div className="ops-inv-error" role="alert">
        <p className="err">{describeApiError(query.error)}</p>
        <button type="button" className="btn ghost" onClick={() => query.refetch()}>Retry</button>
      </div>
    );
  }
  if (!data) return null;

  const canPlan = isOwner && !marysBranch;
  const showPlan = canPlan && (mode === 'plan' || (isTomorrow && !run));

  return (
    <div className="mr-page">
      <header className="ops-inv-head">
        <div>
          <h1>Morning run</h1>
          <p className="muted ops-inv-summary">
            {formatDayLabel(data.run_date)}
            {run ? ` · ${run.lines.length} ${run.lines.length === 1 ? 'item' : 'items'}` : ' · not planned yet'}
          </p>
        </div>
        {run && run.lines.length > 0 && (
          <button type="button" className="btn ghost mr-copy-btn" onClick={copyWhatsApp}>
            {copied ? <Check size={16} weight="bold" aria-hidden="true" /> : <Copy size={16} weight="bold" aria-hidden="true" />}
            <span>{copied ? 'Copied' : 'Copy'}</span>
          </button>
        )}
      </header>

      <div className="mr-toolbar">
        <div className="seg" role="group" aria-label="Run date">
          <button
            type="button"
            aria-pressed={!isTomorrow}
            onClick={() => { if (!okToLeave()) return; setPickedDate(data.today); setMode('run'); }}
          >
            Today ({formatDayLabel(data.today)})
          </button>
          <button
            type="button"
            aria-pressed={isTomorrow}
            onClick={() => { if (!okToLeave()) return; setPickedDate(data.tomorrow); if (canPlan) setMode('plan'); }}
          >
            Tomorrow ({formatDayLabel(data.tomorrow)})
          </button>
        </div>
        {canPlan && (
          <div className="seg" role="group" aria-label="View mode">
            <button type="button" aria-pressed={!showPlan} onClick={() => { if (!showPlan || okToLeave()) setMode('run'); }}>Checklist</button>
            <button type="button" aria-pressed={showPlan} onClick={() => { if (showPlan || okToLeave()) setMode('plan'); }}>Edit plan</button>
          </div>
        )}
      </div>

      {marysBranch ? (
        <MarysRunView lines={run?.lines ?? []} />
      ) : showPlan ? (
        <PlanEditor
          key={`${data.run_date}:${run?.id ?? 'new'}:${run?.lines.length ?? 0}`}
          runDate={data.run_date}
          isTomorrow={isTomorrow}
          initialNote={run?.note ?? ''}
          existingLines={run?.lines ?? []}
          items={itemsQuery.data?.items ?? []}
          onSaved={() => setMode('run')}
        />
      ) : (
        <ManagerRunChecklist
          runId={run?.id ?? null}
          lines={run?.lines ?? []}
          items={itemsQuery.data?.items ?? []}
          canPlan={canPlan}
          onStartPlan={() => setMode('plan')}
        />
      )}
    </div>
  );
}

function MarysRunView({ lines }: { lines: MarketRunLine[] }) {
  if (lines.length === 0) {
    return <p className="muted">No market drops planned for Mary's Kitchen on this day.</p>;
  }
  return (
    <section className="mr-card mr-card-mk">
      <div className="mr-card-head">
        <h2>Coming to Mary's Kitchen</h2>
        <Link to="/admin/ops/transfers" className="btn ghost ops-link-btn">Open transfers</Link>
      </div>
      <ul className="mr-list">
        {lines.map(ln => {
          const qty = num(ln.actual_marys_qty ?? ln.planned_marys_qty);
          const statusLabel = ln.transfer_status === 'received'
            ? 'Received'
            : ln.transfer_status === 'adjusted'
              ? 'Received (adjusted)'
              : ln.status === 'dropped_mk' || ln.status === 'delivered_lily' || ln.status === 'priced'
                ? 'Dropped · tap Transfers to confirm'
                : 'Planned';
          return (
            <li key={ln.id} className="mr-item">
              <div className="mr-item-top">
                <span className="mr-item-name">{ln.name}</span>
                <span className="mr-item-qty n">{trim(qty)} {ln.unit}</span>
              </div>
              <div className="mr-item-meta">
                <span className="muted">{statusLabel}{ln.note ? ` · ${ln.note}` : ''}</span>
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function PlanEditor({
  runDate,
  isTomorrow,
  initialNote,
  existingLines,
  items,
  onSaved,
}: {
  runDate: string;
  isTomorrow: boolean;
  initialNote: string;
  existingLines: MarketRunLine[];
  items: { id: number; name: string; unit: string; brand?: string | null; is_active?: boolean }[];
  onSaved: () => void;
}) {
  const savePlan = useSaveMarketRunPlan();
  const [note, setNote] = useState(initialNote);
  const [rows, setRows] = useState<DraftPlanRow[]>(() =>
    existingLines.map(ln => ({
      item_id: ln.item_id,
      name: ln.name,
      unit: ln.unit,
      marys: String(num(ln.planned_marys_qty)),
      lily: String(num(ln.planned_lily_qty)),
      is_fixed_price: ln.is_fixed_price,
      note: ln.note ?? '',
      locked: ln.status !== 'planned',
    })),
  );
  useWarnIfEdited([note, rows]);
  const [pickId, setPickId] = useState('');

  const availableItems = useMemo(() => {
    const used = new Set(rows.map(r => r.item_id));
    return items.filter(i => !used.has(i.id));
  }, [items, rows]);

  const addItem = (idStr: string) => {
    const it = items.find(i => String(i.id) === idStr);
    if (!it) return;
    setRows(prev => [
      ...prev,
      { item_id: it.id, name: it.name, unit: it.unit, marys: '0', lily: '1', is_fixed_price: isFixedPrice(it.name), note: '', locked: false },
    ]);
    setPickId('');
  };

  const updateRow = (idx: number, patch: Partial<DraftPlanRow>) => {
    setRows(prev => prev.map((r, i) => (i === idx ? { ...r, ...patch } : r)));
  };

  const removeRow = (idx: number) => {
    setRows(prev => prev.filter((_, i) => i !== idx));
  };

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    const lines: PlanLinePayload[] = rows
      .filter(r => !r.locked)
      .map(r => ({
        item_id: r.item_id,
        planned_marys_qty: Math.max(0, Number(r.marys) || 0),
        planned_lily_qty: Math.max(0, Number(r.lily) || 0),
        is_fixed_price: r.is_fixed_price,
        note: r.note.trim() || null,
      }))
      .filter(l => l.planned_marys_qty + l.planned_lily_qty > 0);
    savePlan.mutate(
      { runDate, note: note.trim() || null, lines },
      {
        onSuccess: () => {
          toast.success(`Morning plan saved (${lines.length} ${lines.length === 1 ? 'item' : 'items'})`);
          onSaved();
        },
      },
    );
  };

  return (
    <form className="mr-card" onSubmit={handleSave}>
      <h2>Plan split for {formatDayLabel(runDate)}</h2>
      <p className="muted">
        Set Mary's Kitchen and Lily Cafe quantities. Total to buy at the market adds up automatically.{' '}
        {isTomorrow && <><Link to="/admin/ops/order">Vendor orders</Link> can fill this in, with what's low already ticked.</>}
      </p>

      <div className="mr-add-row">
        <select
          aria-label="Add item to morning run"
          value={pickId}
          onChange={e => addItem(e.target.value)}
        >
          <option value="">+ Add item to plan…</option>
          {availableItems.map(it => (
            <option key={it.id} value={it.id}>
              {it.name}{it.brand ? ` (${it.brand})` : ''} · {it.unit}
            </option>
          ))}
        </select>
      </div>

      {rows.length === 0 ? (
        <p className="muted">Pick chicken, vegetables, or other morning items above.</p>
      ) : (
        <ul className="mr-plan-list">
          {rows.map((row, idx) => {
            const total = (Number(row.marys) || 0) + (Number(row.lily) || 0);
            return (
              <li key={row.item_id} className="mr-plan-item">
                <div className="mr-plan-top">
                  <strong>{row.name}</strong>
                  <span className="muted n">Total: {trim(total)} {row.unit}</span>
                  {!row.locked && (
                    <button
                      type="button"
                      className="icon-btn"
                      aria-label={`Remove ${row.name}`}
                      onClick={() => removeRow(idx)}
                    >
                      <Trash size={18} aria-hidden="true" />
                    </button>
                  )}
                </div>
                {row.locked ? (
                  <p className="muted">Already in progress ({trim(Number(row.marys))} Mary's · {trim(Number(row.lily))} Lily)</p>
                ) : (
                  <div className="mr-plan-fields">
                    <label className="mr-field-mk">
                      <span>Mary's ({row.unit})</span>
                      <input
                        type="number" inputMode="decimal" min={0} step="0.01"
                        value={row.marys} onChange={e => updateRow(idx, { marys: e.target.value })}
                      />
                    </label>
                    <label className="mr-field-lily">
                      <span>Lily ({row.unit})</span>
                      <input
                        type="number" inputMode="decimal" min={0} step="0.01"
                        value={row.lily} onChange={e => updateRow(idx, { lily: e.target.value })}
                      />
                    </label>
                    <label className="mr-field-note">
                      <span>Note</span>
                      <input
                        type="text" maxLength={300} placeholder="boneless, ripe…"
                        value={row.note} onChange={e => updateRow(idx, { note: e.target.value })}
                      />
                    </label>
                    <label className="mr-fixed-check">
                      <input
                        type="checkbox"
                        checked={row.is_fixed_price}
                        onChange={e => updateRow(idx, { is_fixed_price: e.target.checked })}
                      />
                      <span>Fixed price (pre-fills Daily Sheet)</span>
                    </label>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}

      <label className="mr-run-note">
        <span>Run note (optional)</span>
        <input type="text" maxLength={300} value={note} onChange={e => setNote(e.target.value)} placeholder="Check fresh coriander" />
      </label>

      {savePlan.isError && <p role="alert" className="err">{describeApiError(savePlan.error)}</p>}
      <div className="ops-actions">
        <button type="submit" className="btn" disabled={savePlan.isPending || rows.length === 0}>
          {savePlan.isPending ? 'Saving…' : 'Save morning plan'}
        </button>
      </div>
    </form>
  );
}

function ManagerRunChecklist({
  runId,
  lines,
  items,
  canPlan,
  onStartPlan,
}: {
  runId: number | null;
  lines: MarketRunLine[];
  items: { id: number; name: string; unit: string; brand?: string | null }[];
  canPlan: boolean;
  onStartPlan: () => void;
}) {
  const addLine = useAddMarketRunLine();
  const [adding, setAdding] = useState(false);
  const [newItemId, setNewItemId] = useState('');
  const [newMarys, setNewMarys] = useState('0');
  const [newLily, setNewLily] = useState('1');
  useUnsavedChanges(adding && newItemId !== '');
  const [reopened, setReopened] = useState<{ s1?: boolean; s2?: boolean; s3?: boolean }>({});

  if (!runId || lines.length === 0) {
    return (
      <div className="mr-card">
        <p className="muted">No morning market run planned for this day yet.</p>
        {canPlan && (
          <button type="button" className="btn" onClick={onStartPlan}>Plan morning run</button>
        )}
      </div>
    );
  }

  const marysLines = lines.filter(ln => num(ln.planned_marys_qty) > 0 || num(ln.actual_marys_qty) > 0);
  const lilyLines = lines.filter(ln => num(ln.actual_lily_qty ?? ln.planned_lily_qty) > 0 || ln.status === 'dropped_mk');
  const unpricedCount = lines.filter(ln => ln.status === 'delivered_lily').length;
  const allPickedUp = lines.every(ln => ln.status !== 'planned');
  const allMarysDropped = marysLines.length > 0 && marysLines.every(ln => ln.status !== 'planned');
  const allLilyDelivered = lilyLines.length > 0 && lilyLines.every(ln => ln.status === 'delivered_lily' || ln.status === 'priced');

  const s1Collapsed = allPickedUp && !reopened.s1 && !adding;
  const s2Collapsed = allMarysDropped && !reopened.s2;
  const s3Collapsed = allLilyDelivered && !reopened.s3;

  const submitAdhoc = (e: React.FormEvent) => {
    e.preventDefault();
    if (!newItemId) return;
    addLine.mutate(
      {
        runId,
        line: {
          item_id: Number(newItemId),
          planned_marys_qty: Math.max(0, Number(newMarys) || 0),
          planned_lily_qty: Math.max(0, Number(newLily) || 0),
        },
      },
      {
        onSuccess: () => {
          setAdding(false);
          setNewItemId('');
          setNewMarys('0');
          setNewLily('1');
        },
      },
    );
  };

  return (
    <div className="mr-stops">
      {unpricedCount > 0 && (
        <div className="mr-banner">
          <span>
            <b>{unpricedCount}</b> {unpricedCount === 1 ? 'item' : 'items'} delivered — add itemized invoice on Daily Sheet.
          </span>
          <Link to="/admin/ops/sheet" className="btn ghost ops-link-btn">Open Daily Sheet</Link>
        </div>
      )}

      {/* Stop 1: Market total shopping list */}
      <section className={`mr-card${s1Collapsed ? ' is-collapsed' : ''}`}>
        {allPickedUp ? (
          <button
            type="button"
            className="mr-stop-toggle"
            aria-expanded={!s1Collapsed}
            onClick={() => setReopened(r => ({ ...r, s1: s1Collapsed }))}
          >
            <h2>Stop 1 · Market pickup</h2>
            <span className="mr-stop-status">
              <span className="pill ok mr-pill-tick"><TickMark />{lines.length} picked</span>
              <CaretDown size={16} weight="bold" aria-hidden="true" className={!s1Collapsed ? 'open' : undefined} />
            </span>
          </button>
        ) : (
          <div className="mr-card-head">
            <h2>Stop 1 · Market pickup</h2>
            <button type="button" className="btn ghost" onClick={() => setAdding(a => !a)}>
              <Plus size={16} weight="bold" aria-hidden="true" />
              <span>Add item</span>
            </button>
          </div>
        )}

        {!s1Collapsed && (
          <>
            {allPickedUp && (
              <div className="mr-card-head">
                <span className="muted">All items accounted for.</span>
                <button type="button" className="btn ghost" onClick={() => setAdding(a => !a)}>
                  <Plus size={16} weight="bold" aria-hidden="true" />
                  <span>Add item</span>
                </button>
              </div>
            )}

            {adding && (
              <form className="mr-adhoc" onSubmit={submitAdhoc}>
                <select required value={newItemId} onChange={e => setNewItemId(e.target.value)} aria-label="Item">
                  <option value="">Choose item…</option>
                  {items.map(it => (
                    <option key={it.id} value={it.id}>{it.name} ({it.unit})</option>
                  ))}
                </select>
                <div className="mr-adhoc-qtys">
                  <label>
                    <span>Mary's</span>
                    <input type="number" inputMode="decimal" min={0} step="0.01" value={newMarys} onChange={e => setNewMarys(e.target.value)} />
                  </label>
                  <label>
                    <span>Lily</span>
                    <input type="number" inputMode="decimal" min={0} step="0.01" value={newLily} onChange={e => setNewLily(e.target.value)} />
                  </label>
                </div>
                {addLine.isError && <p role="alert" className="err">{describeApiError(addLine.error)}</p>}
                <button type="submit" className="btn" disabled={addLine.isPending}>
                  {addLine.isPending ? 'Adding…' : 'Add to run'}
                </button>
              </form>
            )}

            <ul className="mr-list">
              {lines.map(ln => {
                const total = num(ln.actual_bought_qty ?? ln.planned_total_qty);
                const m = num(ln.actual_marys_qty ?? ln.planned_marys_qty);
                const l = num(ln.actual_lily_qty ?? ln.planned_lily_qty);
                return (
                  <li key={ln.id} className="mr-item">
                    <div className="mr-item-top">
                      <span className="mr-item-name">{ln.name}</span>
                      <span className="mr-item-qty n">{trim(total)} {ln.unit}</span>
                    </div>
                    <div className="mr-item-meta">
                      <span className="muted">
                        {m > 0 ? `Mary's ${trim(m)}` : ''}
                        {m > 0 && l > 0 ? ' · ' : ''}
                        {l > 0 ? `Lily ${trim(l)}` : ''}
                        {ln.note ? ` · ${ln.note}` : ''}
                      </span>
                      {ln.status === 'priced' && <span className="pill ok mr-pill-tick"><TickMark />Priced</span>}
                      {ln.status === 'delivered_lily' && <span className="pill ok mr-pill-tick"><TickMark />Delivered</span>}
                    </div>
                  </li>
                );
              })}
            </ul>
          </>
        )}
      </section>

      {/* Stop 2: Mary's Kitchen drop (pink-tinted) */}
      {marysLines.length > 0 && (
        <section className={`mr-card mr-card-mk${s2Collapsed ? ' is-collapsed' : ''}`}>
          {allMarysDropped ? (
            <button
              type="button"
              className="mr-stop-toggle"
              aria-expanded={!s2Collapsed}
              onClick={() => setReopened(r => ({ ...r, s2: s2Collapsed }))}
            >
              <h2>Stop 2 · Drop at Mary's Kitchen</h2>
              <span className="mr-stop-status">
                <span className="pill ok mr-pill-tick"><TickMark />All dropped</span>
                <CaretDown size={16} weight="bold" aria-hidden="true" className={!s2Collapsed ? 'open' : undefined} />
              </span>
            </button>
          ) : (
            <h2>Stop 2 · Drop at Mary's Kitchen</h2>
          )}
          {!s2Collapsed && (
            <>
              <p className="muted">Tap Dropped as you hand over each item. Edit weight only if it differed from plan.</p>
              <ul className="mr-list">
                {marysLines.map(ln => <MarysDropRow key={ln.id} line={ln} />)}
              </ul>
            </>
          )}
        </section>
      )}

      {/* Stop 3: Lily Cafe delivery (yellow-tinted) */}
      <section className={`mr-card mr-card-lily${s3Collapsed ? ' is-collapsed' : ''}`}>
        {allLilyDelivered ? (
          <button
            type="button"
            className="mr-stop-toggle"
            aria-expanded={!s3Collapsed}
            onClick={() => setReopened(r => ({ ...r, s3: s3Collapsed }))}
          >
            <h2>Stop 3 · Deliver to Lily Cafe</h2>
            <span className="mr-stop-status">
              <span className="pill ok mr-pill-tick"><TickMark />All delivered</span>
              <CaretDown size={16} weight="bold" aria-hidden="true" className={!s3Collapsed ? 'open' : undefined} />
            </span>
          </button>
        ) : (
          <h2>Stop 3 · Deliver to Lily Cafe</h2>
        )}
        {!s3Collapsed && (
          <>
            <p className="muted">Remaining stock goes to Lily. Invoice prices are entered next on Today's Daily Sheet.</p>
            <ul className="mr-list">
              {lilyLines.map(ln => <LilyDeliverRow key={ln.id} line={ln} />)}
            </ul>
          </>
        )}
      </section>
    </div>
  );
}

function MarysDropRow({ line }: { line: MarketRunLine }) {
  const drop = useDropAtMarys();
  const [editing, setEditing] = useState(false);
  const [bought, setBought] = useState(String(num(line.actual_bought_qty ?? line.planned_total_qty)));
  const [marysQty, setMarysQty] = useState(String(num(line.actual_marys_qty ?? line.planned_marys_qty)));
  useUnsavedChanges(editing && (
    Number(bought) !== num(line.actual_bought_qty ?? line.planned_total_qty)
    || Number(marysQty) !== num(line.actual_marys_qty ?? line.planned_marys_qty)));

  const dropped = line.status === 'dropped_mk' || line.status === 'delivered_lily' || line.status === 'priced';
  const shownMarys = num(line.actual_marys_qty ?? line.planned_marys_qty);

  const submit = () => {
    drop.mutate(
      { lineId: line.id, actual_bought_qty: Number(bought), actual_marys_qty: Number(marysQty) },
      {
        onSuccess: () => {
          setEditing(false);
          toast.success(`${line.name} dropped at Mary's (${trim(Number(marysQty))} ${line.unit})`);
        },
      },
    );
  };

  return (
    <li className="mr-item">
      <div className="mr-item-top">
        <div>
          <span className="mr-item-name">{line.name}</span>
          <span className="muted mr-sub">
            Leave <b>{trim(shownMarys)} {line.unit}</b> at Mary's
            {line.note ? ` · ${line.note}` : ''}
          </span>
        </div>
        {dropped && !editing ? (
          <div className="mr-done-wrap">
            <span className="pill ok mr-pill-tick">
              <TickMark />
              {line.transfer_status === 'received' ? 'Confirmed' : 'Dropped'}
            </span>
            {line.status !== 'priced' && line.transfer_status !== 'received' && (
              <button type="button" className="text-btn" onClick={() => setEditing(true)}>Edit</button>
            )}
          </div>
        ) : !editing ? (
          <div className="mr-row-acts">
            <button type="button" className="text-btn" onClick={() => setEditing(true)}>Edit qty</button>
            <button type="button" className="btn" disabled={drop.isPending} onClick={submit}>
              {drop.isPending ? 'Saving…' : 'Dropped'}
            </button>
          </div>
        ) : null}
      </div>

      {editing && (
        <div className="mr-inline-edit">
          <label>
            <span>Bought ({line.unit})</span>
            <input type="number" inputMode="decimal" min={0.01} step="0.01" value={bought} onChange={e => setBought(e.target.value)} />
          </label>
          <label>
            <span>Left at Mary's ({line.unit})</span>
            <input type="number" inputMode="decimal" min={0} step="0.01" value={marysQty} onChange={e => setMarysQty(e.target.value)} />
          </label>
          <div className="mr-inline-acts">
            <button type="button" className="btn ghost" onClick={() => setEditing(false)}>Cancel</button>
            <button type="button" className="btn" disabled={drop.isPending} onClick={submit}>
              {drop.isPending ? 'Saving…' : 'Save drop'}
            </button>
          </div>
        </div>
      )}
      {drop.isError && <p role="alert" className="err">{describeApiError(drop.error)}</p>}
    </li>
  );
}

function LilyDeliverRow({ line }: { line: MarketRunLine }) {
  const deliver = useDeliverToLily();
  const [editing, setEditing] = useState(false);
  const [lilyQty, setLilyQty] = useState(String(num(line.actual_lily_qty ?? line.planned_lily_qty)));
  useUnsavedChanges(editing && Number(lilyQty) !== num(line.actual_lily_qty ?? line.planned_lily_qty));

  const delivered = line.status === 'delivered_lily' || line.status === 'priced';
  const shownLily = num(line.actual_lily_qty ?? line.planned_lily_qty);

  const submit = () => {
    deliver.mutate(
      { lineId: line.id, actual_lily_qty: Number(lilyQty) },
      {
        onSuccess: () => {
          setEditing(false);
          toast.success(`${line.name} delivered to Lily (${trim(Number(lilyQty))} ${line.unit})`);
        },
      },
    );
  };

  return (
    <li className="mr-item">
      <div className="mr-item-top">
        <div>
          <span className="mr-item-name">{line.name}</span>
          <span className="muted mr-sub">
            Deliver <b>{trim(shownLily)} {line.unit}</b> to Lily
          </span>
        </div>
        {delivered && !editing ? (
          <span className="pill ok mr-pill-tick">
            <TickMark />
            {line.status === 'priced' ? `Priced · ${rupees(num(line.total_amount))}` : 'Delivered · needs invoice'}
          </span>
        ) : !editing ? (
          <div className="mr-row-acts">
            <button type="button" className="text-btn" onClick={() => setEditing(true)}>Edit qty</button>
            <button type="button" className="btn" disabled={deliver.isPending} onClick={submit}>
              {deliver.isPending ? 'Saving…' : 'Delivered'}
            </button>
          </div>
        ) : null}
      </div>

      {editing && (
        <div className="mr-inline-edit">
          <label>
            <span>Delivered to Lily ({line.unit})</span>
            <input type="number" inputMode="decimal" min={0} step="0.01" value={lilyQty} onChange={e => setLilyQty(e.target.value)} />
          </label>
          <div className="mr-inline-acts">
            <button type="button" className="btn ghost" onClick={() => setEditing(false)}>Cancel</button>
            <button type="button" className="btn" disabled={deliver.isPending} onClick={submit}>
              {deliver.isPending ? 'Saving…' : 'Save'}
            </button>
          </div>
        </div>
      )}
      {deliver.isError && <p role="alert" className="err">{describeApiError(deliver.error)}</p>}
    </li>
  );
}

/**
 * Embedded on Today's Lily Daily Sheet: shows delivered morning-run items waiting
 * for their itemized invoice total. Chicken pre-fills its known fixed rate.
 */
export function MorningRunInvoiceCard() {
  const { branch } = useAuth();
  const query = useMarketRun(undefined);
  if (branch === 'mk') return null;

  const pending = (query.data?.run?.lines ?? []).filter(ln => ln.status === 'delivered_lily');
  if (pending.length === 0) return null;

  return (
    <section className="mr-card mr-invoice-card" aria-label="Morning run invoices">
      <div className="mr-card-head">
        <h2>Morning run — enter invoice prices</h2>
        <Link to="/admin/ops/run" className="text-btn">View run</Link>
      </div>
      <p className="muted">
        Saving posts the full purchase to Lily's Daily Sheet and prices Mary's Kitchen's drop at the same rate.
      </p>
      <ul className="mr-list">
        {pending.map(ln => <InvoicePriceRow key={ln.id} line={ln} />)}
      </ul>
    </section>
  );
}

function InvoicePriceRow({ line }: { line: MarketRunLine }) {
  const priceLine = usePriceRunLine();
  const bought = num(line.actual_bought_qty ?? line.planned_total_qty);
  const marys = num(line.actual_marys_qty ?? line.planned_marys_qty);
  const fixedRate = line.is_fixed_price ? num(line.unit_price ?? line.suggested_unit_price) : 0;
  const [totalText, setTotalText] = useState(() => (fixedRate > 0 ? String(Math.round(fixedRate * bought)) : ''));

  useWarnIfEdited(totalText);

  const typedTotal = Number(totalText);
  const computedRate = bought > 0 && typedTotal > 0 ? Math.round((typedTotal / bought) * 100) / 100 : null;

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!(typedTotal > 0)) return;
    priceLine.mutate(
      { lineId: line.id, total_amount: typedTotal },
      {
        onSuccess: () => {
          toast.success(`${line.name} saved · ${rupees(typedTotal)}`);
        },
      },
    );
  };

  return (
    <li className="mr-item">
      <form className="mr-inv-form" onSubmit={submit}>
        <div className="mr-inv-info">
          <span className="mr-item-name">{line.name}</span>
          <span className="muted mr-sub">
            Bought <b>{trim(bought)} {line.unit}</b>
            {marys > 0 ? ` (${trim(marys)} → Mary's, ${trim(bought - marys)} → Lily)` : ' (Lily)'}
            {line.is_fixed_price && fixedRate > 0 ? ` · fixed ₹${trim(fixedRate)}/${line.unit}` : ''}
          </span>
          {computedRate != null && (
            <span className="muted mr-sub">Rate: ₹{trim(computedRate)} / {line.unit}</span>
          )}
        </div>
        <div className="mr-inv-ctl">
          <input
            type="number"
            inputMode="decimal"
            min={0.01}
            step="0.01"
            required
            aria-label={`Invoice total for ${line.name}`}
            placeholder="₹ total"
            value={totalText}
            onChange={e => setTotalText(e.target.value)}
          />
          <button type="submit" className="btn" disabled={priceLine.isPending || !(typedTotal > 0)}>
            {priceLine.isPending ? 'Saving…' : 'Save'}
          </button>
        </div>
      </form>
      {priceLine.isError && <p role="alert" className="err">{describeApiError(priceLine.error)}</p>}
    </li>
  );
}
