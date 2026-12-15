/**
 * Per-staff whole-month attendance & advances sheet (LaborBook style).
 *
 * Every day of the selected month is listed in one scrollable sheet. On a phone a day is a
 * single tap (P / A) or the more menu (⋮) for P + P, P + 1/2, 1/2, PL, Off and the OT day;
 * on a wide screen the owner gets every status and OT in the row itself. The admin marks
 * today only, once.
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
  OWNER_STATUSES, STATUS_SHORT, STATUS_WORDS, WEEKDAYS, markClass,
  useAddAdvance, useDeleteAdvance, useEditAdvance, useSaveDay, useStaffMonth,
  type Advance, type StaffMonthDay, type Status,
} from './attendanceApi';

const fmtMonth = (m: string) =>
  new Date(`${m}-01T00:00`).toLocaleDateString('en-IN', { month: 'long', year: 'numeric' });

const fmtDayLong = (d: string) =>
  new Date(`${d}T00:00`).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' });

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
  const [menuOt, setMenuOt] = useState(false);

  // Which day's advance modal is open (owner only)
  const [advDay, setAdvDay] = useState<StaffMonthDay | null>(null);
  const [editingAdv, setEditingAdv] = useState<Advance | null>(null);
  const [advAmount, setAdvAmount] = useState('');
  const [advNote, setAdvNote] = useState('');

  useUnsavedChanges(
    (!!menuDay && (menuStatus !== menuDay.status || menuOt !== Number(menuDay.overtime_hours) > 0))
    || (!!advDay && (Number(advAmount) !== Number(editingAdv?.amount ?? 0) || advNote !== (editingAdv?.note ?? ''))));

  const data = query.data;

  const changeMonth = (next: string) => {
    if (!next) return;
    setMonth(next);
    setSearchParams({ month: next }, { replace: true });
  };

  const quickMark = (row: StaffMonthDay, next: Status | null, ot = Number(row.overtime_hours) > 0) => {
    if (!row.editable || saveDay.isPending) return;
    saveDay.mutate({
      day: row.day,
      rows: [{ staff_id: id, status: next, overtime_hours: next && ot ? '1' : '0' }],
    });
  };

  const openMenu = (row: StaffMonthDay) => {
    setMenuDay(row);
    setMenuStatus(row.status);
    setMenuOt(Number(row.overtime_hours) > 0);
  };

  const saveMenu = (statusOverride?: Status | null) => {
    if (!menuDay) return;
    const status = statusOverride !== undefined ? statusOverride : menuStatus;
    const ot = status && menuOt ? '1' : '0';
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
      ...(t.overtime_days ? [`OT days: ${t.overtime_days}`] : []),
      ...(Number(t.advance_total) ? [`Total Advance: ₹${Number(t.advance_total).toLocaleString('en-IN')}`] : []),
    ];
    const digits = (data.phone || '').replace(/\D/g, '');
    const phone = digits.length === 10 ? `91${digits}` : digits;
    const url = `https://wa.me/${phone}?text=${encodeURIComponent(lines.join('\n'))}`;
    window.open(url, '_blank', 'noopener,noreferrer');
  };

  const err = saveDay.error ?? addAdv.error ?? editAdv.error ?? delAdv.error;

  return (
    <div className={`lb-page${isOwner ? ' is-owner' : ''}`}>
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
          {isOwner && data && (
            <button type="button" className="lb-share" aria-label={`Share to ${data.name} on WhatsApp`} onClick={shareWhatsApp}>
              <WhatsappLogo size={20} weight="fill" className="lb-wa-ico" /> Share
            </button>
          )}
        </div>

        {data && (
          <p className="lb-summary">
            <span>Total Present - <b>{data.totals.present + data.totals.double + data.totals.one_half + data.totals.half}</b></span>
            <span> · </span>
            <span>Total Absent - <b>{data.totals.absent}</b></span>
            {data.totals.overtime_days > 0 && (
              <><span> · </span><span>OT days - <b>{data.totals.overtime_days}</b></span></>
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
                {isOwner && <th className="lb-col-adv">Advance</th>}
              </tr>
            </thead>
            <tbody>
              {data.days.map(row => {
                const dayNum = Number(row.day.slice(8, 10));
                const wd = WEEKDAYS[row.weekday];
                const ot = Number(row.overtime_hours) > 0;
                const dayAdvTotal = row.advances.reduce((s, a) => s + Number(a.amount), 0);
                const inline = isOwner && row.editable; // every status in the row, wide screens only

                return (
                  <tr key={row.day} className={!row.editable && isOwner ? 'is-dim' : undefined /* the admin can edit almost nothing: don't grey it all */}>
                    <td className="lb-col-date">
                      <div className="lb-date-num">{dayNum}</div>
                      <div className="lb-date-wd">{wd}</div>
                    </td>

                    <td className="lb-col-att">
                      {inline && (
                        <div className="lb-inline">
                          <div className="att-marks" role="group" aria-label={`${fmtDayLong(row.day)}: status`}>
                            {OWNER_STATUSES.map(s => (
                              <button
                                key={s} type="button" aria-pressed={row.status === s} disabled={saveDay.isPending}
                                className={markClass(s, row.status === s)} title={STATUS_WORDS[s]}
                                aria-label={`${STATUS_WORDS[s]}, ${fmtDayLong(row.day)}`}
                                onClick={() => quickMark(row, row.status === s ? null : s)}
                              >{STATUS_SHORT[s]}</button>
                            ))}
                          </div>
                          <button
                            type="button" className="att-ot" aria-pressed={ot} disabled={!row.status || saveDay.isPending}
                            title={row.status ? 'Overtime day' : 'Mark the day first'} aria-label={`Overtime day, ${fmtDayLong(row.day)}`}
                            onClick={() => quickMark(row, row.status, !ot)}
                          >OT</button>
                        </div>
                      )}
                      <div className={`lb-att-cell${inline ? ' lb-compact' : ''}`}>
                        <div className="lb-att-main">
                          {row.status ? (
                            <>
                              <button
                                type="button"
                                className={markClass(row.status, true)}
                                disabled={!row.editable || !isOwner}
                                onClick={() => openMenu(row)}
                                title="Change attendance"
                                aria-label={`${STATUS_WORDS[row.status]}, ${fmtDayLong(row.day)}${isOwner ? ': change' : ''}`}
                              >
                                {STATUS_SHORT[row.status]}
                              </button>
                              {ot && (
                                <button
                                  type="button"
                                  className="lb-ot-tag"
                                  disabled={!row.editable || !isOwner}
                                  onClick={() => isOwner && openMenu(row)}
                                >
                                  OT
                                </button>
                              )}
                            </>
                          ) : row.editable ? (
                            <div className="lb-quick">
                              <button
                                type="button"
                                className={markClass('present')}
                                aria-label={`Present, ${fmtDayLong(row.day)}`}
                                disabled={saveDay.isPending}
                                onClick={() => quickMark(row, 'present')}
                              >
                                P
                              </button>
                              <button
                                type="button"
                                className={markClass('absent')}
                                aria-label={`Absent, ${fmtDayLong(row.day)}`}
                                disabled={saveDay.isPending}
                                onClick={() => quickMark(row, 'absent')}
                              >
                                A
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
                          <button
                            type="button"
                            className="lb-adv-cell"
                            aria-label={`₹${dayAdvTotal} advance, ${fmtDayLong(row.day)}: edit`}
                            onClick={() => openAdvance(row, row.advances[0])}
                          >
                            <span className="lb-adv-amt">₹ {dayAdvTotal.toLocaleString('en-IN')}</span>
                            <PencilSimple size={16} />
                          </button>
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
                  aria-pressed={menuStatus === s}
                  onClick={() => setMenuStatus(s)}
                >
                  <span className={markClass(s, true)} aria-hidden="true">{STATUS_SHORT[s]}</span>
                  <span>{STATUS_WORDS[s]}</span>
                </button>
              ))}
            </div>

            <div className="lb-ot-field">
              <span>Overtime: you add the amount on the Pay page</span>
              <div>
                <button type="button" className="att-ot" aria-pressed={menuOt} disabled={!menuStatus} onClick={() => setMenuOt(v => !v)}>
                  OT day
                </button>
              </div>
              {!menuStatus && <small className="muted">Pick an attendance status above first.</small>}
            </div>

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
