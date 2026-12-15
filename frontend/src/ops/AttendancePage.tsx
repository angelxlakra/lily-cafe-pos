/**
 * Daily attendance: one row per staff member for a day, one status each, plus an OT-day toggle.
 * Phone-first. Nothing saves until Save. The admin marks today only, P or A, once; the owner
 * marks or changes any day, ahead included. Pay lives on the owner's Pay page.
 */

import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import LoadingSpinner from '../components/LoadingSpinner';
import { currentBranch, tokenClaims } from '../api/client';
import { useAuth } from '../hooks/useAuth';
import { describeApiError } from '../utils/apiError';
import { localDate } from '../utils/formatDateTime';
import {
  ADMIN_STATUSES, OWNER_STATUSES, STATUS_SHORT, STATUS_WORDS, markClass,
  useMarkDay, useSaveDay, type Status,
} from './attendanceApi';

type Mark = { status: Status | null; overtime_hours: string };
type Draft = Record<number, Mark>;

const differs = (mark: Mark, saved: { status: Status | null; overtime_hours: string | number }) =>
  mark.status !== saved.status || Number(mark.overtime_hours || 0) !== Number(saved.overtime_hours);

// Unsaved marks outlive leaving the page: the menu is one tap away from Save.
// Kept per role too, since an admin can't save an owner's marks.
const draftKey = (day: string) => `attendance-draft:${tokenClaims().role}:${currentBranch()}:${day}`;
const readDraft = (day: string): Draft => {
  try {
    return JSON.parse(sessionStorage.getItem(draftKey(day)) ?? '{}');
  } catch {
    return {};
  }
};
const writeDraft = (day: string, marks: Draft | null) => {
  try {
    if (marks) sessionStorage.setItem(draftKey(day), JSON.stringify(marks));
    else sessionStorage.removeItem(draftKey(day));
  } catch {
    // Storage off: marks last until the page is left.
  }
};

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

  // A fresh day (or a reload after saving) starts from what the server has, plus any marks not saved yet.
  useEffect(() => {
    if (query.data) {
      // Only marks that still differ: one already saved must not come back over a later correction.
      const stored = readDraft(day);
      const kept: Draft = Object.fromEntries(query.data.rows
        .filter(r => !r.locked && stored[r.staff_id] && differs(stored[r.staff_id], r))
        .map(r => [r.staff_id, stored[r.staff_id]]));
      writeDraft(day, Object.keys(kept).length ? kept : null);
      setDraft(Object.fromEntries(query.data.rows.map(r => [
        r.staff_id,
        kept[r.staff_id] ?? { status: r.status, overtime_hours: String(Number(r.overtime_hours)) },
      ])));
    }
  }, [query.data, day]);

  const changed = useMemo(() => (query.data?.rows ?? []).filter(r => {
    const d = draft[r.staff_id];
    return d && differs(d, r);
  }), [draft, query.data]);

  const set = (id: number, patch: Partial<Draft[number]>) => {
    save.reset();
    const mark = { ...draft[id], ...patch };
    setDraft(prev => ({ ...prev, [id]: mark }));
    writeDraft(day, { ...readDraft(day), [id]: mark });
  };
  const go = (next: string) => {
    if (changed.length && !window.confirm('Leave this day without saving?')) return;
    writeDraft(day, null);
    save.reset();
    setDay(next);
  };
  const submit = () => save.mutate({
    day,
    rows: changed.map(r => ({ staff_id: r.staff_id, status: draft[r.staff_id].status, overtime_hours: draft[r.staff_id].overtime_hours || '0' })),
  }, { onSuccess: () => writeDraft(day, null) });

  const rows = query.data?.rows ?? [];
  const unmarked = rows.filter(r => !r.locked && !draft[r.staff_id]?.status).length;

  return (
    <div className="att">
      <h1>Attendance</h1>
      <p className="muted">{dayLabel(day)}{query.data?.weekly_off && ' · weekly off'}</p>

      {isOwner && (
        <div className="ops-filters ops-day">
          <button type="button" className="btn ghost" aria-label="Previous day" onClick={() => go(shiftDay(day, -1))}>‹</button>
          <label>
            <span className="sr-only">Day</span>
            <input type="date" value={day} onChange={e => e.target.value && go(e.target.value)} />
          </label>
          <button type="button" className="btn ghost" aria-label="Next day" onClick={() => go(shiftDay(day, 1))}>›</button>
          {day !== today && <button type="button" className="btn ghost" onClick={() => go(today)}>Today</button>}
        </div>
      )}

      {query.isLoading ? (
        <p className="muted"><LoadingSpinner /> Loading…</p>
      ) : query.isError ? (
        <p role="alert" className="err">{describeApiError(query.error)}</p>
      ) : rows.length === 0 ? (
        <p className="muted">No staff yet. The owner adds them in Staff list.</p>
      ) : (
        <>
          <ul className="att-list">
            {rows.map(r => {
              const d = draft[r.staff_id] ?? { status: r.status, overtime_hours: '0' };
              // Once saved, only the owner changes a mark.
              const adminLockedMark = !isOwner && r.status !== null;
              return (
                <li key={r.staff_id} className="att-row">
                  <div className="att-name">
                    <Link to={`/admin/ops/attendance/staff/${r.staff_id}?month=${day.slice(0, 7)}`} className="linkish">
                      <b>{r.name}</b> <span className="muted" style={{ fontSize: 12 }}>Month ›</span>
                    </Link>
                    {r.locked && <span className="pill ok">Paid · locked</span>}
                    {adminLockedMark && !ADMIN_STATUSES.includes(r.status!) && <span className="pill">{STATUS_SHORT[r.status!]} (owner)</span>}
                    {!r.locked && !d.status && (
                      <span className="pill">{query.data?.weekly_off ? 'Weekly off unless marked' : 'Not marked'}</span>
                    )}
                  </div>
                  <div className="att-marks" role="group" aria-label={`${r.name}: status`}>
                    {allowedStatuses.map(s => (
                      <button
                        key={s} type="button" aria-pressed={d.status === s} disabled={r.locked || adminLockedMark}
                        className={markClass(s, d.status === s)} title={STATUS_WORDS[s]} aria-label={STATUS_WORDS[s]}
                        onClick={() => set(r.staff_id, d.status === s ? { status: null, overtime_hours: '0' } : { status: s })}
                      >{STATUS_SHORT[s]}</button>
                    ))}
                  </div>
                  {isOwner && (
                    <button
                      type="button" className="att-ot" aria-pressed={Number(d.overtime_hours) > 0}
                      disabled={r.locked || !d.status} title={d.status ? 'Overtime day' : 'Mark the day first'}
                      onClick={() => set(r.staff_id, { overtime_hours: Number(d.overtime_hours) > 0 ? '0' : '1' })}
                    >OT</button>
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
