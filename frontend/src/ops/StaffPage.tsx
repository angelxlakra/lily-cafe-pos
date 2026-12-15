/** Owner: the staff list (people, not logins), their pay, and the café's attendance rules. */

import { useUnsavedChanges, useWarnIfEdited } from '../hooks/useUnsavedChanges';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import LoadingSpinner from '../components/LoadingSpinner';
import { describeApiError } from '../utils/apiError';
import { rupees } from '../utils/costing';
import { localDate } from '../utils/formatDateTime';
import {
  PAY_TYPE_LABELS, WEEKDAYS, useSaveSettings, useSaveStaff, useStaff, useStaffSettings,
  type PayType, type Staff, type StaffIn, type StaffSettings,
} from './attendanceApi';

const shortDate = (d: string) => new Date(`${d}T00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
const payUnit = (t: PayType) => (t === 'daily' ? '/ day' : t === 'hourly' ? '/ hr' : '/ mo');

const BLANK: StaffIn = {
  name: '', phone: '', monthly_salary: '', pay_type: 'monthly', hours_per_day: '8',
  overtime_rate: '0', joined_on: localDate(), left_on: null,
};

/** A visible either/or choice, in words. */
function Toggle({ label, value, words, onChange }: { label: string; value: boolean; words: [string, string]; onChange: (v: boolean) => void }) {
  return (
    <div className="seg" role="group" aria-label={label}>
      <button type="button" aria-pressed={value} onClick={() => onChange(true)}>{words[0]}</button>
      <button type="button" aria-pressed={!value} onClick={() => onChange(false)}>{words[1]}</button>
    </div>
  );
}

export default function StaffPage() {
  const staff = useStaff();
  const [editing, setEditing] = useState<Staff | 'new' | null>(null);

  return (
    <div>
      <h1>Staff list</h1>
      <p className="muted">The people who work here and what they're paid. Attendance is marked on the Attendance page.</p>

      <div className="ops-actions">
        <button type="button" className="btn" onClick={() => setEditing('new')}>Add staff</button>
      </div>

      {editing && <StaffForm key={editing === 'new' ? 'new' : editing.id} staff={editing === 'new' ? null : editing} onDone={() => setEditing(null)} />}

      {staff.isLoading ? <p className="muted"><LoadingSpinner /> Loading…</p>
        : staff.isError ? <p role="alert" className="err">{describeApiError(staff.error)}</p>
        : !staff.data?.length ? <p className="muted">No staff yet.</p>
        : (
          <div className="ops-wrap">
            <table className="ops-t">
              <thead>
                <tr><th>Name</th><th>Phone</th><th className="n">Pay rate</th><th className="n">Hours / day</th><th>Joined</th><th className="x"><span className="sr-only">Actions</span></th></tr>
              </thead>
              <tbody>
                {staff.data.map(s => (
                  <tr key={s.id} className={s.left_on ? 'sub' : undefined}>
                    <td>
                      <Link to={`/admin/ops/attendance/staff/${s.id}`} className="linkish"><b>{s.name}</b></Link>
                      {s.left_on && <> <span className="pill">Left {shortDate(s.left_on)}</span></>}
                    </td>
                    <td>{s.phone || '—'}</td>
                    <td className="n">{rupees(s.monthly_salary)} <span className="muted">{payUnit(s.pay_type)}</span></td>
                    <td className="n">{s.hours_per_day} h</td>
                    <td>{shortDate(s.joined_on)}</td>
                    <td className="x">
                      <Link to={`/admin/ops/attendance/staff/${s.id}`} className="btn ghost">Sheet</Link>{' '}
                      <button type="button" className="btn ghost" onClick={() => setEditing(s)}>Edit</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

      <Rules />
    </div>
  );
}

function StaffForm({ staff, onDone }: { staff: Staff | null; onDone: () => void }) {
  const [form, setForm] = useState<StaffIn>(staff ? { ...staff, phone: staff.phone ?? '' } : BLANK);
  useWarnIfEdited(form);
  const save = useSaveStaff();
  const set = (patch: Partial<StaffIn>) => setForm(f => ({ ...f, ...patch }));
  const rateLabel = form.pay_type === 'daily' ? 'Daily rate (₹)' : form.pay_type === 'hourly' ? 'Hourly rate (₹)' : 'Monthly salary (₹)';
  return (
    <form
      className="ops-form att-card"
      onSubmit={e => {
        e.preventDefault();
        save.mutate({ ...form, overtime_rate: '0', phone: form.phone || null, id: staff?.id }, { onSuccess: onDone });
      }}
    >
      <h2>{staff ? `Edit ${staff.name}` : 'Add staff'}</h2>
      <label>Name<input required value={form.name} onChange={e => set({ name: e.target.value })} /></label>
      <label>Phone<input type="tel" value={form.phone ?? ''} onChange={e => set({ phone: e.target.value })} /></label>
      <div>
        <span className="lbl">Salary type</span>
        <div className="seg" role="group" aria-label="Salary type">
          {(['monthly', 'daily', 'hourly'] as PayType[]).map(t => (
            <button key={t} type="button" aria-pressed={form.pay_type === t} onClick={() => set({ pay_type: t })}>
              {PAY_TYPE_LABELS[t]}
            </button>
          ))}
        </div>
      </div>
      <label>{rateLabel}<input required type="number" inputMode="decimal" min="0" step="0.01" value={form.monthly_salary} onChange={e => set({ monthly_salary: e.target.value })} /></label>
      <label>
        Hours per day
        <input required type="number" inputMode="decimal" min="1" max="24" step="0.5" value={form.hours_per_day} onChange={e => set({ hours_per_day: e.target.value })} />
        <span className="muted">Overtime: mark OT days on attendance, then add the amount on the Pay page.</span>
      </label>
      <label>Joined on<input required type="date" value={form.joined_on} onChange={e => set({ joined_on: e.target.value })} /></label>
      {staff && (
        <div>
          <Toggle label="Still working here?" value={!form.left_on} words={['Works here', 'Has left']} onChange={v => set({ left_on: v ? null : localDate() })} />
          {form.left_on && (
            <label>Last working day
              <input required type="date" min={form.joined_on} value={form.left_on} onChange={e => set({ left_on: e.target.value })} />
              <span className="muted">Paid up to and including this day.</span>
            </label>
          )}
        </div>
      )}
      {save.isError && <p role="alert" className="err">{describeApiError(save.error)}</p>}
      <div className="ops-actions">
        <button type="submit" className="btn" disabled={save.isPending}>{save.isPending ? 'Saving…' : 'Save'}</button>
        <button type="button" className="btn ghost" onClick={onDone}>Cancel</button>
      </div>
    </form>
  );
}

function Rules() {
  const query = useStaffSettings();
  const save = useSaveSettings();
  const [form, setForm] = useState<StaffSettings | null>(null);
  useEffect(() => { if (query.data) setForm(query.data); }, [query.data]);
  const key = (s: StaffSettings) => JSON.stringify({ ...s, paid_leaves_per_month: Number(s.paid_leaves_per_month) });
  useUnsavedChanges(!!form && !!query.data && key(form) !== key(query.data));
  if (!form) return null;
  const set = (patch: Partial<StaffSettings>) => { save.reset(); setForm(f => f && { ...f, ...patch }); };
  const toggleDay = (d: number) => set({ weekly_offs: form.weekly_offs.includes(d) ? form.weekly_offs.filter(x => x !== d) : [...form.weekly_offs, d].sort() });

  return (
    <section className="att-card att-rules" aria-label="Attendance rules">
      <h2>Attendance rules</h2>
      <div>
        <span className="lbl">Weekly off</span>
        <div className="chips">
          {WEEKDAYS.map((w, i) => (
            <button key={w} type="button" className={`chip${form.weekly_offs.includes(i) ? ' on' : ''}`} aria-pressed={form.weekly_offs.includes(i)} onClick={() => toggleDay(i)}>{w}</button>
          ))}
        </div>
      </div>
      <div>
        <span className="lbl">Weekly offs are</span>
        <Toggle label="Weekly offs are" value={form.weekly_off_paid} words={['Paid', 'Unpaid']} onChange={v => set({ weekly_off_paid: v })} />
      </div>
      <label>
        <span className="lbl">Paid leaves a month</span>
        <input type="number" inputMode="decimal" min="0" max="31" step="0.5" value={form.paid_leaves_per_month} onChange={e => set({ paid_leaves_per_month: e.target.value })} />
      </label>
      <div>
        <span className="lbl">Unused paid leave</span>
        <Toggle label="Unused paid leave" value={form.carry_over} words={['Carries over', 'Lapses each month']} onChange={v => set({ carry_over: v })} />
      </div>
      {save.isError && <p role="alert" className="err">{describeApiError(save.error)}</p>}
      <div className="ops-actions">
        <button type="button" className="btn" disabled={save.isPending} onClick={() => save.mutate({ ...form, paid_leaves_per_month: form.paid_leaves_per_month || '0' })}>
          {save.isPending ? 'Saving…' : 'Save rules'}
        </button>
        {save.isSuccess && <span className="muted">Saved.</span>}
      </div>
    </section>
  );
}
