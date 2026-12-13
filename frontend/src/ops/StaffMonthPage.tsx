/**
 * Per-staff whole-month attendance & advances sheet (LaborBook style).
 *
 * Every day of the selected month is listed in one scrollable sheet and can be
 * updated directly with a single tap (A / P) or via the more menu (⋮) for
 * P + P, P + 1/2, 1/2, PL, Off, and Overtime hours (owner only).
 */

import { useUnsavedChanges } from '../hooks/useUnsavedChanges';
import { useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { ArrowLeft, DotsThreeVertical, PencilSimple, Trash, WhatsappLogo } from '@phosphor-icons/react';
import LoadingSpinner from '../components/LoadingSpinner';
import { useAuth } from '../hooks/useAuth';
import { describeApiError } from '../utils/apiError';
import { localDate } from '../utils/formatDateTime';
import {
  OWNER_STATUSES, STATUS_SHORT, STATUS_WORDS, WEEKDAYS,
  useAddAdvance, useDeleteAdvance, useEditAdvance, useSaveDay, useStaffMonth,
  type Advance, type StaffMonthDay, type Status,
} from './attendanceApi';

const fmtMonth = (m: string) =>
  new Date(`${m}-01T00:00`).toLocaleDateString('en-IN', { month: 'long', year: 'numeric' });

const fmtDayLong = (d: string) =>
  new Date(`${d}T00:00`).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' });

const badgeClass = (status: Status): string => {
  if (status === 'present' || status === 'double' || status === 'one_half') return 'lb-pill is-green';
  if (status === 'absent') return 'lb-pill is-red';
  if (status === 'leave') return 'lb-pill is-blue';
  if (status === 'half') return 'lb-pill is-amber';
  return 'lb-pill is-muted';
};

export default function StaffMonthPage() {
  const { staffId } = useParams();
  const id = Number(staffId);
  const navigate = useNavigate();
  const { isOwner } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const initialMonth = searchParams.get('month') || localDate().slice(0, 7);
  const [month, setMonth] = useState(initialMonth);

  const query = useStaffMonth(id, month);
  const saveDay = useSaveDay();
  const addAdv = useAddAdvance();
  const editAdv = useEditAdvance();
  const delAdv = useDeleteAdvance();

  // Which day's attendance menu (⋮) is open (owner only)
  const [menuDay, setMenuDay] = useState<StaffMonthDay | null>(null);
  const [menuStatus, setMenuStatus] = useState<Status | null>(null);
  const [menuOt, setMenuOt] = useState('0');

  // Which day's advance modal is open (owner only)
  const [advDay, setAdvDay] = useState<StaffMonthDay | null>(null);
  const [editingAdv, setEditingAdv] = useState<Advance | null>(null);
  const [advAmount, setAdvAmount] = useState('');
  const [advNote, setAdvNote] = useState('');

  useUnsavedChanges(
    (!!menuDay && (menuStatus !== menuDay.status || Number(menuOt) !== Number(menuDay.overtime_hours)))
    || (!!advDay && (Number(advAmount) !== Number(editingAdv?.amount ?? 0) || advNote !== (editingAdv?.note ?? ''))));

  const data = query.data;

  const changeMonth = (next: string) => {
    if (!next) return;
    setMonth(next);
    setSearchParams({ month: next }, { replace: true });
  };

  const quickMark = (row: StaffMonthDay, next: Status | null) => {
    if (!row.editable || saveDay.isPending) return;
    saveDay.mutate({
      day: row.day,
      rows: [{ staff_id: id, status: next, overtime_hours: next ? row.overtime_hours || '0' : '0' }],
    });
  };

  const openMenu = (row: StaffMonthDay) => {
    setMenuDay(row);
    setMenuStatus(row.status);
    setMenuOt(Number(row.overtime_hours) ? row.overtime_hours : '');
  };

  const saveMenu = (statusOverride?: Status | null) => {
    if (!menuDay) return;
    const status = statusOverride !== undefined ? statusOverride : menuStatus;
    const ot = status ? (menuOt.trim() || '0') : '0';
    saveDay.mutate(
      { day: menuDay.day, rows: [{ staff_id: id, status, overtime_hours: ot }] },
      { onSuccess: () => setMenuDay(null) },
    );
  };

  const openAdvance = (row: StaffMonthDay, existing?: Advance) => {
    setAdvDay(row);
    setEditingAdv(existing ?? null);
    setAdvAmount(existing ? String(Number(existing.amount)) : '');
    setAdvNote(existing?.note ?? '');
  };

  const saveAdvance = (e: React.FormEvent) => {
    e.preventDefault();
    if (!advDay || !advAmount) return;
    if (editingAdv) {
      editAdv.mutate(
        { id, advanceId: editingAdv.id, amount: advAmount, note: advNote },
        { onSuccess: () => setAdvDay(null) },
      );
    } else {
      addAdv.mutate(
        { id, day: advDay.day, amount: advAmount, note: advNote },
        { onSuccess: () => setAdvDay(null) },
      );
    }
  };

  const shareWhatsApp = () => {
    if (!data) return;
    const t = data.totals;
    const presentTotal = t.present + t.double + t.one_half + t.half;
    const lines = [
      `*${data.name} — ${fmtMonth(data.month)}*`,
      `Present: ${presentTotal}${t.double ? ` (incl. ${t.double} P+P)` : ''}${t.one_half ? ` (incl. ${t.one_half} P+1/2)` : ''}${t.half ? ` (incl. ${t.half} 1/2)` : ''}`,
      `Absent: ${t.absent}`,
      ...(t.leave ? [`Paid Leave: ${t.leave}`] : []),
      ...(Number(t.overtime_hours) ? [`Overtime: ${t.overtime_hours} hrs`] : []),
      ...(Number(t.advance_total) ? [`Total Advance: ₹${Number(t.advance_total).toLocaleString('en-IN')}`] : []),
    ];
    const digits = (data.phone || '').replace(/\D/g, '');
    const phone = digits.length === 10 ? `91${digits}` : digits;
    const url = `https://wa.me/${phone}?text=${encodeURIComponent(lines.join('\n'))}`;
    window.open(url, '_blank', 'noopener,noreferrer');
  };

  const err = saveDay.error ?? addAdv.error ?? editAdv.error ?? delAdv.error;

  return (
    <div className="lb-page">
      {/* Header matching LaborBook layout */}
      <header className="lb-head">
        <div className="lb-head-top">
          <button type="button" className="lb-back" aria-label="Back" onClick={() => navigate(-1)}>
            <ArrowLeft size={20} weight="bold" />
          </button>
          <div className="lb-avatar" aria-hidden="true">
            {(data?.name || '?').trim().charAt(0).toUpperCase()}
          </div>
          <div className="lb-title">
            <h1>{data?.name || 'Staff'}</h1>
          </div>
          <label className="lb-month-pick">
            <span className="sr-only">Month</span>
            <input type="month" value={month} onChange={e => changeMonth(e.target.value)} />
          </label>
        </div>

        {data && (
          <p className="lb-summary">
            <span>Total Present - <b>{data.totals.present + data.totals.double + data.totals.one_half + data.totals.half}</b></span>
            <span> · </span>
            <span>Total Absent - <b>{data.totals.absent}</b></span>
            {Number(data.totals.overtime_hours) > 0 && (
              <><span> · </span><span>OT - <b>{data.totals.overtime_hours}h</b></span></>
            )}
            {isOwner && Number(data.totals.advance_total) > 0 && (
              <><span> · </span><span className="lb-adv-sum">Advance - <b>₹{Number(data.totals.advance_total).toLocaleString('en-IN')}</b></span></>
            )}
          </p>
        )}

        {data?.locked && (
          <p className="lb-locked">
            This month is marked paid ({data.paid_on}). Unmark it on the Pay page to make changes.
          </p>
        )}
        {err && <p role="alert" className="err">{describeApiError(err)}</p>}
      </header>

      {query.isLoading ? (
        <p className="muted"><LoadingSpinner /> Loading…</p>
      ) : query.isError ? (
        <p role="alert" className="err">{describeApiError(query.error)}</p>
      ) : data && (
        <div className="lb-table-wrap">
          <table className="lb-table">
            <thead>
              <tr>
                <th className="lb-col-date">Date</th>
                <th className="lb-col-att">Attendance</th>
                {isOwner && <th className="lb-col-adv">₹ Advance Amt</th>}
              </tr>
            </thead>
            <tbody>
              {data.days.map(row => {
                const dayNum = Number(row.day.slice(8, 10));
                const wd = WEEKDAYS[row.weekday];
                const ot = Number(row.overtime_hours);
                const dayAdvTotal = row.advances.reduce((s, a) => s + Number(a.amount), 0);
                const adminLockedMark = !isOwner && row.status !== null && row.status !== 'present' && row.status !== 'absent';

                return (
                  <tr key={row.day} className={!row.editable ? 'is-dim' : undefined}>
                    <td className="lb-col-date">
                      <div className="lb-date-num">{dayNum}</div>
                      <div className="lb-date-wd">{wd}</div>
                    </td>

                    <td className="lb-col-att">
                      <div className="lb-att-cell">
                        <div className="lb-att-main">
                          {row.status ? (
                            <>
                              <button
                                type="button"
                                className={badgeClass(row.status)}
                                disabled={!row.editable || adminLockedMark}
                                onClick={() => {
                                  if (isOwner) openMenu(row);
                                  else quickMark(row, null);
                                }}
                                title={isOwner ? 'Change attendance' : 'Clear mark'}
                              >
                                {STATUS_SHORT[row.status]}
                              </button>
                              {ot > 0 && (
                                <button
                                  type="button"
                                  className="lb-ot-tag"
                                  disabled={!row.editable || !isOwner}
                                  onClick={() => isOwner && openMenu(row)}
                                >
                                  OT {row.overtime_hours}h
                                </button>
                              )}
                            </>
                          ) : row.editable ? (
                            <div className="lb-quick">
                              <button
                                type="button"
                                className="lb-qbtn is-a"
                                disabled={saveDay.isPending}
                                onClick={() => quickMark(row, 'absent')}
                              >
                                A
                              </button>
                              <button
                                type="button"
                                className="lb-qbtn is-p"
                                disabled={saveDay.isPending}
                                onClick={() => quickMark(row, 'present')}
                              >
                                P
                              </button>
                            </div>
                          ) : (
                            <span className="muted lb-dash">{row.weekly_off ? 'Off' : '—'}</span>
                          )}
                        </div>

                        {isOwner && row.editable && (
                          <button
                            type="button"
                            className="lb-dots"
                            aria-label={`More options for ${row.day}`}
                            onClick={() => openMenu(row)}
                          >
                            <DotsThreeVertical size={20} weight="bold" />
                          </button>
                        )}
                      </div>
                    </td>

                    {isOwner && (
                      <td className="lb-col-adv">
                        {dayAdvTotal > 0 ? (
                          <div className="lb-adv-cell">
                            <span className="lb-adv-amt">₹ {dayAdvTotal.toLocaleString('en-IN')}</span>
                            <button
                              type="button"
                              className="lb-adv-edit"
                              aria-label={`Edit advance on ${row.day}`}
                              onClick={() => openAdvance(row, row.advances[0])}
                            >
                              <PencilSimple size={16} />
                            </button>
                          </div>
                        ) : (
                          <button
                            type="button"
                            className="lb-adv-empty"
                            onClick={() => openAdvance(row)}
                          >
                            ₹ Advance
                          </button>
                        )}
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* Floating WhatsApp Share Button (owner only) */}
      {isOwner && data && (
        <button type="button" className="lb-share" onClick={shareWhatsApp}>
          <WhatsappLogo size={20} weight="fill" className="lb-wa-ico" />
          <span>Share to {data.name}</span>
        </button>
      )}

      {/* Owner Attendance & OT Modal */}
      {menuDay && (
        <div className="lb-backdrop" onClick={() => setMenuDay(null)}>
          <div className="lb-sheet" onClick={e => e.stopPropagation()} role="dialog" aria-modal="true">
            <div className="lb-sheet-head">
              <h2>{fmtDayLong(menuDay.day)}</h2>
              <button type="button" className="btn ghost" onClick={() => setMenuDay(null)}>Close</button>
            </div>
            <div className="lb-status-grid">
              {OWNER_STATUSES.map(s => (
                <button
                  key={s}
                  type="button"
                  className={`lb-opt${menuStatus === s ? ' is-active' : ''}`}
                  onClick={() => setMenuStatus(s)}
                >
                  <span className={badgeClass(s)}>{STATUS_SHORT[s]}</span>
                  <span>{STATUS_WORDS[s]}</span>
                </button>
              ))}
            </div>

            <label className="lb-ot-field">
              <span>OT — Overtime hours (paid at regular hourly rate)</span>
              <input
                type="number"
                inputMode="decimal"
                min="0"
                max="24"
                step="0.25"
                placeholder="0"
                value={menuOt}
                disabled={!menuStatus}
                onChange={e => setMenuOt(e.target.value)}
              />
              {!menuStatus && <small className="muted">Pick an attendance status above before adding OT hours.</small>}
            </label>

            <div className="lb-sheet-actions">
              {menuDay.status && (
                <button
                  type="button"
                  className="btn ghost"
                  disabled={saveDay.isPending}
                  onClick={() => saveMenu(null)}
                >
                  Clear day
                </button>
              )}
              <button
                type="button"
                className="btn"
                disabled={saveDay.isPending}
                onClick={() => saveMenu()}
              >
                {saveDay.isPending ? 'Saving…' : 'Save'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Owner Advance Add/Edit Modal */}
      {advDay && (
        <div className="lb-backdrop" onClick={() => setAdvDay(null)}>
          <form className="lb-sheet" onSubmit={saveAdvance} onClick={e => e.stopPropagation()} role="dialog" aria-modal="true">
            <div className="lb-sheet-head">
              <h2>{editingAdv ? 'Edit advance' : 'Add advance'} · {fmtDayLong(advDay.day)}</h2>
              <button type="button" className="btn ghost" onClick={() => setAdvDay(null)}>Close</button>
            </div>

            {advDay.advances.length > 1 && (
              <div className="lb-adv-list">
                {advDay.advances.map(a => (
                  <button
                    key={a.id}
                    type="button"
                    className={`chip${editingAdv?.id === a.id ? ' on' : ''}`}
                    onClick={() => { setEditingAdv(a); setAdvAmount(String(Number(a.amount))); setAdvNote(a.note ?? ''); }}
                  >
                    ₹{Number(a.amount)} {a.note ? `· ${a.note}` : ''}
                  </button>
                ))}
                <button
                  type="button"
                  className={`chip${!editingAdv ? ' on' : ''}`}
                  onClick={() => { setEditingAdv(null); setAdvAmount(''); setAdvNote(''); }}
                >
                  + New
                </button>
              </div>
            )}

            <label className="lb-ot-field">
              <span>Amount (₹)</span>
              <input
                required
                type="number"
                inputMode="decimal"
                min="1"
                step="1"
                autoFocus
                placeholder="e.g. 500"
                value={advAmount}
                onChange={e => setAdvAmount(e.target.value)}
              />
            </label>
            <label className="lb-ot-field">
              <span>Note (optional)</span>
              <input
                value={advNote}
                placeholder="e.g. cash advance"
                onChange={e => setAdvNote(e.target.value)}
              />
            </label>

            <div className="lb-sheet-actions">
              {editingAdv && (
                <button
                  type="button"
                  className="btn ghost"
                  disabled={delAdv.isPending}
                  onClick={() => {
                    if (window.confirm('Delete this advance?')) {
                      delAdv.mutate({ id, advanceId: editingAdv.id }, { onSuccess: () => setAdvDay(null) });
                    }
                  }}
                >
                  <Trash size={15} /> Delete
                </button>
              )}
              <button type="submit" className="btn" disabled={addAdv.isPending || editAdv.isPending}>
                {addAdv.isPending || editAdv.isPending ? 'Saving…' : 'Save advance'}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
