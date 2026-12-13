/** Owner: a month's pay for everyone, each payslip with its maths, advances and the paid mark. */

import { useUnsavedChanges } from '../hooks/useUnsavedChanges';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import LoadingSpinner from '../components/LoadingSpinner';
import { describeApiError } from '../utils/apiError';
import { rupees } from '../utils/costing';
import { localDate } from '../utils/formatDateTime';
import {
  useAddAdvance, useAdvances, useDeleteAdvance, useMarkPaid, usePay, useSetRepayment, type Payslip,
} from './attendanceApi';

const n = (v: string | number) => Number(v);
const days = (v: string | number) => {
  const x = n(v);
  return Number.isInteger(x) ? String(x) : `${Math.floor(x) || ''}${x % 1 === 0.5 ? '½' : (x % 1).toFixed(2).slice(1)}`;
};
const monthLabel = (m: string) => new Date(`${m}-01T00:00`).toLocaleDateString('en-IN', { month: 'long', year: 'numeric' });
const shortDate = (d: string) => new Date(`${d}T00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });

export default function PayPage() {
  const [month, setMonth] = useState(localDate().slice(0, 7));
  const [open, setOpen] = useState<number | null>(null);
  const pay = usePay(month);
  const slips = pay.data ?? [];
  const slip = slips.find(s => s.staff_id === open);

  return (
    <div>
      <h1>Pay</h1>
      <div className="ops-filters">
        <label>
          <span className="sr-only">Month</span>
          <input type="month" value={month} onChange={e => { if (e.target.value) { setMonth(e.target.value); setOpen(null); } }} />
        </label>
      </div>

      {pay.isLoading ? <p className="muted"><LoadingSpinner /> Loading…</p>
        : pay.isError ? <p role="alert" className="err">{describeApiError(pay.error)}</p>
        : !slips.length ? <p className="muted">Nobody on the staff list worked this month.</p>
        : (
          <div className="ops-wrap">
            <table className="ops-t att-pay">
              <thead>
                <tr><th>Name</th><th className="n">Net</th><th>Paid</th><th className="n">Days paid</th><th className="n">Gross</th><th className="n">Overtime</th><th className="n">Repayment</th></tr>
              </thead>
              <tbody>
                {slips.map(s => (
                  <tr key={s.staff_id} className="click" aria-selected={s.staff_id === open} onClick={() => setOpen(s.staff_id === open ? null : s.staff_id)}>
                    <td className="name"><button type="button" className="linkish" aria-expanded={s.staff_id === open}>{s.name}</button></td>
                    <td className="n"><b>{rupees(s.net)}</b></td>
                    <td>{s.paid_on ? <span className="pill ok">Paid {shortDate(s.paid_on)}</span> : <span className="pill warn">Due</span>}</td>
                    <td className="n">{days(s.paid_days)} / {s.days_in_month}</td>
                    <td className="n">{rupees(s.gross)}</td>
                    <td className="n">{rupees(s.overtime)}</td>
                    <td className="n">{n(s.repayment) ? `− ${rupees(s.repayment)}` : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

      {slip && <PayslipCard key={`${slip.staff_id}-${month}`} slip={slip} />}
    </div>
  );
}

function PayslipCard({ slip }: { slip: Payslip }) {
  const c = slip.counts;
  const paid = !!slip.paid_on;
  const setRepayment = useSetRepayment();
  const markPaid = useMarkPaid();
  const [repayment, setRep] = useState(String(n(slip.repayment)));
  const [paidOn, setPaidOn] = useState(localDate());
  useEffect(() => setRep(String(n(slip.repayment))), [slip.repayment]);
  const args = { id: slip.staff_id, month: slip.month };
  const repDirty = n(repayment || 0) !== n(slip.repayment);
  useUnsavedChanges(repDirty);
  const err = setRepayment.error ?? markPaid.error;

  const parts = [
    n(c.present) && `${days(c.present)} P`,
    n(c.double) && `${days(c.double)} P+P (${days(n(c.double) * 2)})`,
    n(c.one_half) && `${days(c.one_half)} P+1/2 (${days(n(c.one_half) * 1.5)})`,
    n(c.half) && `${days(c.half)} half ${n(c.half) === 1 ? 'day' : 'days'} (${days(n(c.half) / 2)})`,
    n(c.leave_paid) && `${days(c.leave_paid)} paid leave`,
    n(c.off_paid) && `${days(c.off_paid)} weekly off`,
  ].filter(Boolean);
  const unpaid = [
    n(c.absent) && `${days(c.absent)} absent`,
    n(c.leave_unpaid) && `${days(c.leave_unpaid)} leave over the allowance`,
    n(c.off_unpaid) && `${days(c.off_unpaid)} weekly off (unpaid)`,
    n(c.unmarked) && `${days(c.unmarked)} not marked`,
  ].filter(Boolean);

  return (
    <section className="att-card att-slip" aria-label={`${slip.name}'s payslip`}>
      <h2>
        {slip.name} · {monthLabel(slip.month)}{' '}
        {paid && <span className="pill ok">Paid · figures frozen</span>}{' '}
        <Link to={`/admin/ops/attendance/staff/${slip.staff_id}?month=${slip.month}`} className="btn ghost" style={{ marginLeft: 8 }}>
          Month sheet ›
        </Link>
      </h2>
      {slip.joined_on > `${slip.month}-01` && slip.joined_on.slice(0, 7) === slip.month && (
        <p className="muted">Joined {shortDate(slip.joined_on)}: paid from that day.</p>
      )}
      {slip.left_on?.slice(0, 7) === slip.month && (
        <p className="muted">Last working day {shortDate(slip.left_on)}: paid up to that day.</p>
      )}
      {n(c.unmarked) > 0 && !paid && (
        <p className="att-warn">{days(c.unmarked)} days not marked yet. They pay nothing until marked on the Attendance page.</p>
      )}

      <table className="ops-t att-maths">
        <tbody>
          <tr>
            <td>Day rate</td>
            <td>
              {slip.pay_type === 'daily'
                ? `${rupees(slip.salary)} / day`
                : slip.pay_type === 'hourly'
                  ? `${rupees(slip.salary)} / hr × ${slip.hours_per_day || '8'} h`
                  : `${rupees(slip.salary)} ÷ ${slip.days_in_month} days`}
            </td>
            <td className="n">{rupees(slip.day_rate)}</td>
          </tr>
          <tr><td>Days paid</td><td>{parts.join(' + ') || '—'}</td><td className="n">{days(slip.paid_days)}</td></tr>
          {unpaid.length > 0 && <tr className="sub"><td>Not paid</td><td>{unpaid.join(', ')}</td><td className="n" /></tr>}
          <tr className="sub"><td>Leave</td><td>{days(slip.leave_used)} taken of {days(slip.leave_allowance)} allowed{n(slip.leave_carry_out) ? `; ${days(slip.leave_carry_out)} carries to next month` : ''}</td><td className="n" /></tr>
          <tr>
            <td>Salary</td>
            <td>
              {slip.pay_type === 'monthly' || !slip.pay_type
                ? `${rupees(slip.salary)} × ${days(slip.paid_days)} ÷ ${slip.days_in_month}`
                : `${rupees(slip.day_rate)} × ${days(slip.paid_days)} days`}
            </td>
            <td className="n">{rupees(slip.gross)}</td>
          </tr>
          <tr><td>Overtime</td><td>{days(slip.overtime_hours)} h × {rupees(slip.overtime_rate)}</td><td className="n">+ {rupees(slip.overtime)}</td></tr>
          <tr>
            <td>Advance repaid</td>
            <td>
              Owed {rupees(slip.advance_before)}{paid ? '' : ', take back'}
              {!paid && (
                <span className="amount">
                  ₹<input
                    aria-label="Repayment this month" type="number" inputMode="decimal" min="0" max={n(slip.advance_before)} step="1"
                    value={repayment} onChange={e => { setRepayment.reset(); setRep(e.target.value); }}
                  />
                  {repDirty && (
                    <button type="button" className="btn ghost" disabled={setRepayment.isPending} onClick={() => setRepayment.mutate({ ...args, repayment: repayment || '0' })}>Apply</button>
                  )}
                </span>
              )}
              <span className="src">Still owed after: {rupees(slip.advance_after)}</span>
            </td>
            <td className="n">− {rupees(slip.repayment)}</td>
          </tr>
          <tr className="tot"><td>Net pay</td><td>rounded to the rupee</td><td className="n">{rupees(slip.net)}</td></tr>
        </tbody>
      </table>

      {err && <p role="alert" className="err">{describeApiError(err)}</p>}
      <div className="ops-actions">
        {paid ? (
          <>
            <span>Paid on {shortDate(slip.paid_on!)}{slip.paid_by && ` by ${slip.paid_by}`}.</span>
            <button type="button" className="btn ghost" disabled={markPaid.isPending} onClick={() => markPaid.mutate({ ...args, paid_on: null })}>Unmark paid</button>
          </>
        ) : (
          <>
            <label>
              <span className="sr-only">Paid on</span>
              <input type="date" value={paidOn} onChange={e => setPaidOn(e.target.value)} />
            </label>
            <button type="button" className="btn" disabled={markPaid.isPending || repDirty || !paidOn} onClick={() => markPaid.mutate({ ...args, paid_on: paidOn })}>
              Mark {rupees(slip.net)} paid
            </button>
            {repDirty && <span className="muted">Apply the repayment first.</span>}
          </>
        )}
      </div>

      <AdvancesList id={slip.staff_id} />
    </section>
  );
}

function AdvancesList({ id }: { id: number }) {
  const list = useAdvances(id);
  const add = useAddAdvance();
  const del = useDeleteAdvance();
  const [form, setForm] = useState({ day: localDate(), amount: '', note: '' });
  useUnsavedChanges(form.amount !== '' || form.note.trim() !== '');
  const err = add.error ?? del.error;

  return (
    <div className="att-adv">
      <h3>Advances {list.data && <span className="muted">· still owed {rupees(list.data.balance)}</span>}</h3>
      <form
        className="ops-filters"
        onSubmit={e => { e.preventDefault(); add.mutate({ id, ...form }, { onSuccess: () => setForm(f => ({ ...f, amount: '', note: '' })) }); }}
      >
        <label><span className="sr-only">Date given</span><input type="date" required value={form.day} onChange={e => setForm(f => ({ ...f, day: e.target.value }))} /></label>
        <label><span className="sr-only">Amount</span><input type="number" required inputMode="decimal" min="1" step="1" placeholder="₹ amount" value={form.amount} onChange={e => setForm(f => ({ ...f, amount: e.target.value }))} /></label>
        <label className="grow"><span className="sr-only">Note</span><input placeholder="Note (optional)" maxLength={200} value={form.note} onChange={e => setForm(f => ({ ...f, note: e.target.value }))} /></label>
        <button type="submit" className="btn ghost" disabled={add.isPending}>Log advance</button>
      </form>
      {err && <p role="alert" className="err">{describeApiError(err)}</p>}
      {list.data?.advances.length ? (
        <ul className="att-adv-list">
          {list.data.advances.map(a => (
            <li key={a.id}>
              <span>{shortDate(a.day)}</span>
              <b>{rupees(a.amount)}</b>
              <span className="muted">{a.note}</span>
              <button type="button" className="icon-btn" aria-label={`Delete the ${rupees(a.amount)} advance of ${shortDate(a.day)}`}
                onClick={() => window.confirm(`Delete the ${rupees(a.amount)} advance?`) && del.mutate({ id, advanceId: a.id })}>✕</button>
            </li>
          ))}
        </ul>
      ) : <p className="muted">No advances.</p>}
    </div>
  );
}
