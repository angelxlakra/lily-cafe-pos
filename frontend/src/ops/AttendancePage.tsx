/**
 * Daily attendance: one row per staff member for a day, one status each, plus overtime hours.
 * Phone-first. Nothing saves until Save. Any login can mark; pay lives on the owner's Pay page.
 */

import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import LoadingSpinner from '../components/LoadingSpinner';
import { useAuth } from '../hooks/useAuth';
import { describeApiError } from '../utils/apiError';
import { localDate } from '../utils/formatDateTime';
import {
  ADMIN_STATUSES, OWNER_STATUSES, STATUS_SHORT, STATUS_WORDS,
  useMarkDay, useSaveDay, type Status,
} from './attendanceApi';

type Draft = Record<number, { status: Status | null; overtime_hours: string }>;

const shiftDay = (date: string, days: number) => {
  const d = new Date(`${date}T00:00`);
  d.setDate(d.getDate() + days);
  return localDate(d);
};
const dayLabel = (date: string) =>
  new Date(`${date}T00:00`).toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long' });

export default function AttendancePage() {
  const { isOwner } = useAuth();
  const today = localDate();
  const [day, setDay] = useState(today);
  const query = useMarkDay(day);
  const save = useSaveDay();
  const [draft, setDraft] = useState<Draft>({});
  const allowedStatuses = isOwner ? OWNER_STATUSES : ADMIN_STATUSES;

  // A fresh day (or a reload after saving) starts from what the server has.
  useEffect(() => {
    if (query.data) {
      setDraft(Object.fromEntries(query.data.rows.map(r => [r.staff_id, { status: r.status, overtime_hours: String(Number(r.overtime_hours)) }])));
    }
  }, [query.data]);

  const changed = useMemo(() => (query.data?.rows ?? []).filter(r => {
    const d = draft[r.staff_id];
    return d && (d.status !== r.status || Number(d.overtime_hours || 0) !== Number(r.overtime_hours));
  }), [draft, query.data]);

  const set = (id: number, patch: Partial<Draft[number]>) => {
    save.reset();
    setDraft(prev => ({ ...prev, [id]: { ...prev[id], ...patch } }));
  };
  const go = (next: string) => {
    if (changed.length && !window.confirm('Leave this day without saving?')) return;
    save.reset();
    setDay(next);
  };
  const submit = () => save.mutate({
    day,
    rows: changed.map(r => ({ staff_id: r.staff_id, status: draft[r.staff_id].status, overtime_hours: draft[r.staff_id].overtime_hours || '0' })),
  });

  const rows = query.data?.rows ?? [];
  const unmarked = rows.filter(r => !r.locked && !draft[r.staff_id]?.status).length;

  return (
    <div className="att">
      <h1>Attendance</h1>
      <p className="muted">{dayLabel(day)}{query.data?.weekly_off && ' · weekly off'}</p>

      <div className="ops-filters ops-day">
        <button type="button" className="btn ghost" aria-label="Previous day" onClick={() => go(shiftDay(day, -1))}>‹</button>
        <label>
          <span className="sr-only">Day</span>
          <input type="date" value={day} max={today} onChange={e => e.target.value && go(e.target.value)} />
        </label>
        <button type="button" className="btn ghost" aria-label="Next day" disabled={day >= today} onClick={() => go(shiftDay(day, 1))}>›</button>
        {day !== today && <button type="button" className="btn ghost" onClick={() => go(today)}>Today</button>}
      </div>

      {query.isLoading ? (
        <p className="muted"><LoadingSpinner /> Loading…</p>
      ) : query.isError ? (
        <p role="alert" className="err">{describeApiError(query.error)}</p>
      ) : rows.length === 0 ? (
        <p className="muted">No staff yet. The owner adds them on the Staff page.</p>
      ) : (
        <>
          <ul className="att-list">
            {rows.map(r => {
              const d = draft[r.staff_id] ?? { status: r.status, overtime_hours: '0' };
              const adminLockedMark = !isOwner && r.status !== null && !ADMIN_STATUSES.includes(r.status);
              return (
                <li key={r.staff_id} className="att-row">
                  <div className="att-name">
                    <Link to={`/admin/ops/attendance/staff/${r.staff_id}?month=${day.slice(0, 7)}`} className="linkish">
                      <b>{r.name}</b> <span className="muted" style={{ fontSize: 12 }}>Month ›</span>
                    </Link>
                    {r.locked && <span className="pill ok">Paid · locked</span>}
                    {adminLockedMark && <span className="pill">{STATUS_SHORT[r.status!]} (owner)</span>}
                    {!r.locked && !d.status && (
                      <span className="pill">{query.data?.weekly_off ? 'Weekly off unless marked' : 'Not marked'}</span>
                    )}
                  </div>
                  <div className="seg" role="group" aria-label={`${r.name}: status`}>
                    {allowedStatuses.map(s => (
                      <button
                        key={s} type="button" aria-pressed={d.status === s} disabled={r.locked || adminLockedMark}
                        title={STATUS_WORDS[s]}
                        onClick={() => set(r.staff_id, d.status === s ? { status: null, overtime_hours: '0' } : { status: s })}
                      >{isOwner ? STATUS_SHORT[s] : (s === 'present' ? 'P · Present' : 'A · Absent')}</button>
                    ))}
                  </div>
                  {isOwner && (
                    <label className="att-ot">
                      <span>OT hrs</span>
                      <input
                        type="number" inputMode="decimal" min="0" max="24" step="0.25"
                        value={d.overtime_hours === '0' ? '' : d.overtime_hours} placeholder="0"
                        disabled={r.locked || !d.status}
                        onChange={e => set(r.staff_id, { overtime_hours: e.target.value })}
                      />
                    </label>
                  )}
                </li>
              );
            })}
          </ul>

          <div className="att-save">
            <span className="muted" aria-live="polite">
              {save.isError ? <span className="err">{describeApiError(save.error)}</span>
                : save.isSuccess && !changed.length ? 'Saved.'
                : changed.length ? `${changed.length} changed` + (unmarked ? ` · ${unmarked} not marked` : '')
                : unmarked ? `${unmarked} not marked` : 'Everyone marked.'}
            </span>
            <button type="button" className="btn" disabled={!changed.length || save.isPending} onClick={submit}>
              {save.isPending ? 'Saving…' : 'Save'}
            </button>
          </div>
        </>
      )}
    </div>
  );
}
