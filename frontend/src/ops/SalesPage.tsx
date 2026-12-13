/**
 * Mary's Kitchen daily sales: orders, cash, UPI and card, typed once a day.
 * The total and the average per order are worked out, with the sums shown.
 * Changing a day already entered needs a reason; every change stays listed under it.
 */

import { okToLeave, useUnsavedChanges } from '../hooks/useUnsavedChanges';
import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import apiClient from '../api/client';
import LoadingSpinner from '../components/LoadingSpinner';
import { useAuth } from '../hooks/useAuth';
import { describeApiError } from '../utils/apiError';
import { rupees } from '../utils/costing';
import { formatDateTime, localDate } from '../utils/formatDateTime';
import { salesMaths } from '../utils/sales';

type Num = number | string;
interface Values { orders: Num; cash: Num; upi: Num; card: Num }
interface Edit { old: Values; new: Values; reason: string; edited_by: string; created_at: string }
interface SalesDay extends Values { day: string; total: Num; average: Num | null; recorded_by: string; edits: Edit[] }

const FIELDS = [['orders', 'Orders'], ['cash', 'Cash ₹'], ['upi', 'UPI ₹'], ['card', 'Card ₹']] as const;
const blank = { orders: '', cash: '', upi: '', card: '' };
const valuesOf = (s: Values): Values => ({ orders: Number(s.orders), cash: Number(s.cash), upi: Number(s.upi), card: Number(s.card) });
const daysAgo = (n: number) => { const d = new Date(); d.setDate(d.getDate() - n); return localDate(d); };
const shortDay = (d: string) => new Date(`${d}T00:00`).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' });

/** "₹3,000 + ₹4,500 + ₹500 = ₹8,000" and "₹8,000 ÷ 40 orders = ₹200 per order". */
function Maths({ v }: { v: Values }) {
  const n = (x: Num) => Number(x) || 0;
  const { total, average } = salesMaths(n(v.orders), n(v.cash), n(v.upi), n(v.card));
  return (
    <p className="sales-maths">
      <span>Total: {rupees(n(v.cash))} cash + {rupees(n(v.upi))} UPI + {rupees(n(v.card))} card = <b>{rupees(total)}</b></span>
      <span>Average: {average == null ? 'no orders, so no average' : <>{rupees(total)} ÷ {n(v.orders)} orders = <b>{rupees(average)}</b> per order</>}</span>
    </p>
  );
}

export default function SalesPage() {
  const qc = useQueryClient();
  const { isOwner } = useAuth();
  const today = localDate();
  const [day, setDay] = useState(today);
  const [form, setForm] = useState<Values>(blank);
  const [reason, setReason] = useState('');
  const range = isOwner ? { start: daysAgo(30), end: today } : { start: today, end: today };

  const list = useQuery({
    queryKey: ['marys-sales', range],
    queryFn: () => apiClient.get<SalesDay[]>('/marys/sales', { params: range }).then(r => r.data),
  });
  const existing = list.data?.find(s => s.day === day);
  const save = useMutation({
    mutationFn: () => apiClient.put<SalesDay>(`/marys/sales/${day}`, {
      ...Object.fromEntries(FIELDS.map(([k]) => [k, Number(form[k]) || 0])), reason: reason.trim() || null,
    }).then(r => r.data),
    onSuccess: s => { setReason(''); setForm(valuesOf(s)); qc.invalidateQueries({ queryKey: ['marys-sales'] }); },
  });

  const pickDay = (d: string) => {
    if (!okToLeave()) return;
    const s = list.data?.find(x => x.day === d);
    save.reset(); setDay(d); setReason(''); setForm(s ? valuesOf(s) : blank);
  };
  const base: Values = existing ? valuesOf(existing) : blank;
  useUnsavedChanges(reason.trim() !== '' || FIELDS.some(([k]) => String(form[k]) !== String(base[k])));
  const typed = FIELDS.some(([k]) => form[k] !== '');
  // A day already entered opens with its figures, ready to change.
  useEffect(() => {
    const s = list.data?.find(x => x.day === day);
    if (s && !typed) setForm(valuesOf(s));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [list.data, day]);

  return (
    <div className="waste sales">
      <h1>Daily sales</h1>
      <p className="muted">Mary's Kitchen: the day's orders and what came in by cash, UPI and card. Total and average are worked out. The cash goes to the cash counter.</p>

      <form className={`waste-form${existing ? ' fixing' : ''}`} onSubmit={e => { e.preventDefault(); save.mutate(); }}>
        <h2>{existing ? `Change ${shortDay(day)}` : `Enter ${shortDay(day)}`}</h2>
        {existing && <p className="muted">Already entered by {existing.recorded_by}. Say why it is changing; the old figures stay in the history.</p>}
        <div className="waste-fields">
          <label>Date<input type="date" required value={day} max={today} disabled={!isOwner} onChange={e => pickDay(e.target.value)} /></label>
          {FIELDS.map(([k, label]) => (
            <label key={k}>{label}
              <input required type="number" inputMode={k === 'orders' ? 'numeric' : 'decimal'} min={0} step={k === 'orders' ? 1 : 0.01}
                value={form[k]} onChange={e => { save.reset(); setForm(f => ({ ...f, [k]: e.target.value })); }} />
            </label>
          ))}
          {existing && <label className="wide">Why it's changing<input required maxLength={300} value={reason} onChange={e => setReason(e.target.value)} placeholder="Card total was missed" /></label>}
        </div>
        {typed && <Maths v={form} />}
        {save.isError && <p role="alert" className="err">{describeApiError(save.error)}</p>}
        <div className="ops-actions">
          <button type="submit" className="btn" disabled={save.isPending}>{save.isPending ? 'Saving…' : existing ? 'Save change' : 'Save'}</button>
          {save.isSuccess && <span className="muted" role="status">Saved.</span>}
        </div>
      </form>

      {list.isLoading ? <p className="muted"><LoadingSpinner /> Loading…</p>
        : list.isError ? <p role="alert" className="err">{describeApiError(list.error)}</p>
        : !list.data?.length ? <p className="muted">No sales entered {isOwner ? 'in the last 30 days' : 'today'}.</p>
        : (
          <ul className="sales-days">
            {list.data.map(s => (
              <li key={s.day}>
                <div className="sales-head">
                  <b>{shortDay(s.day)}</b>
                  <span className="muted">by {s.recorded_by}</span>
                  <button type="button" className="btn ghost" onClick={() => pickDay(s.day)}>Change</button>
                </div>
                <Maths v={s} />
                {s.edits.length > 0 && (
                  <details>
                    <summary>{s.edits.length} change{s.edits.length > 1 ? 's' : ''}</summary>
                    <ul>
                      {s.edits.map((e, i) => (
                        <li key={i}>
                          {FIELDS.filter(([k]) => Number(e.old[k]) !== Number(e.new[k])).map(([k, label]) => `${label.replace(' ₹', '')} ${Number(e.old[k])} → ${Number(e.new[k])}`).join(', ') || 'No change'}
                          {' '}· “{e.reason}” · {e.edited_by}, {formatDateTime(e.created_at)}
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
              </li>
            ))}
          </ul>
        )}
    </div>
  );
}
