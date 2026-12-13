/**
 * Waste log: what was thrown away or eaten, newest first. A record only; stock is not touched.
 * Entries are never edited or deleted: "Correct this" adds a new entry that points at the old one.
 */

import { okToLeave, useUnsavedChanges } from '../hooks/useUnsavedChanges';
import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import apiClient from '../api/client';
import LoadingSpinner from '../components/LoadingSpinner';
import { describeApiError } from '../utils/apiError';
import { formatDateTime, localDate } from '../utils/formatDateTime';

interface WasteEntry {
  id: number;
  day: string;
  item: string;
  quantity: string;
  consumed_by: string | null;
  made_by: string | null;
  recorded_by: string;
  created_at: string;
  corrects_id: number | null;
  corrected_by_id: number | null;
}

interface WasteIn {
  day: string;
  item: string;
  quantity: string;
  consumed_by: string;
  made_by: string;
  corrects_id: number | null;
}

const blank = (): WasteIn => ({ day: localDate(), item: '', quantity: '', consumed_by: '', made_by: '', corrects_id: null });
const daysAgo = (n: number) => { const d = new Date(); d.setDate(d.getDate() - n); return localDate(d); };
const shortDay = (d: string) => new Date(`${d}T00:00`).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' });

export default function WastePage() {
  const qc = useQueryClient();
  const [form, setForm] = useState<WasteIn>(blank);
  const [range, setRange] = useState({ start: daysAgo(30), end: '' });
  // What the form was opened with: blank, or the entry being corrected.
  const [start, setStart] = useState(form);
  useUnsavedChanges(JSON.stringify(form) !== JSON.stringify(start));
  const load = (f: WasteIn) => { setForm(f); setStart(f); };
  const formRef = useRef<HTMLFormElement>(null);

  const log = useQuery({
    queryKey: ['waste', range],
    queryFn: () => apiClient.get<WasteEntry[]>('/waste', { params: { start: range.start || undefined, end: range.end || undefined } }).then(r => r.data),
  });
  const add = useMutation({
    mutationFn: (body: WasteIn) => apiClient.post<WasteEntry>('/waste', {
      ...body, consumed_by: body.consumed_by.trim() || null, made_by: body.made_by.trim() || null,
    }).then(r => r.data),
    onSuccess: () => { load(blank()); qc.invalidateQueries({ queryKey: ['waste'] }); },
  });

  const set = (patch: Partial<WasteIn>) => { add.reset(); setForm(f => ({ ...f, ...patch })); };
  const correct = (e: WasteEntry) => {
    if (!okToLeave()) return;
    add.reset();
    load({ day: e.day, item: e.item, quantity: e.quantity, consumed_by: e.consumed_by ?? '', made_by: e.made_by ?? '', corrects_id: e.id });
    formRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    formRef.current?.querySelector('input')?.focus({ preventScroll: true });
  };

  return (
    <div className="waste">
      <h1>Waste log</h1>
      <p className="muted">What was thrown away or eaten by staff. This is a record only: stock isn't changed. Entries can't be edited or deleted; use "Correct this" to fix one.</p>

      <form ref={formRef} className={`waste-form${form.corrects_id ? ' fixing' : ''}`} onSubmit={e => { e.preventDefault(); add.mutate(form); }}>
        <h2>{form.corrects_id ? `Correct #${form.corrects_id}` : 'Add to the log'}</h2>
        {form.corrects_id && <p className="muted">Change what was wrong. #{form.corrects_id} stays in the log, marked as corrected by this one.</p>}
        <div className="waste-fields">
          <label>Date<input required type="date" max={localDate()} value={form.day} onChange={e => set({ day: e.target.value })} /></label>
          <label className="wide">Item<input required maxLength={200} value={form.item} onChange={e => set({ item: e.target.value })} placeholder="Paneer tikka" /></label>
          <label>Quantity<input required maxLength={100} value={form.quantity} onChange={e => set({ quantity: e.target.value })} placeholder="2 plates" /></label>
          <label>Consumed by<input maxLength={100} value={form.consumed_by} onChange={e => set({ consumed_by: e.target.value })} placeholder="Staff lunch, thrown away…" /></label>
          <label>Made by<input maxLength={100} value={form.made_by} onChange={e => set({ made_by: e.target.value })} placeholder="Who cooked it" /></label>
        </div>
        {add.isError && <p role="alert" className="err">{describeApiError(add.error)}</p>}
        <div className="ops-actions">
          <button type="submit" className="btn" disabled={add.isPending}>
            {add.isPending ? 'Saving…' : form.corrects_id ? 'Save correction' : 'Add to log'}
          </button>
          {form.corrects_id && <button type="button" className="btn ghost" onClick={() => load(blank())}>Cancel</button>}
          {add.isSuccess && <span className="muted" role="status">Added #{add.data.id}.</span>}
        </div>
      </form>

      <div className="ops-filters waste-range" role="group" aria-label="Show days">
        <label>From<input type="date" value={range.start} max={range.end || undefined} onChange={e => setRange(r => ({ ...r, start: e.target.value }))} /></label>
        <label>To<input type="date" value={range.end} min={range.start || undefined} onChange={e => setRange(r => ({ ...r, end: e.target.value }))} /></label>
        {(range.start || range.end) && <button type="button" className="btn ghost" onClick={() => setRange({ start: '', end: '' })}>Show all</button>}
      </div>

      {log.isLoading ? <p className="muted"><LoadingSpinner /> Loading…</p>
        : log.isError ? <p role="alert" className="err">{describeApiError(log.error)}</p>
        : !log.data?.length ? <p className="muted">Nothing logged {range.start || range.end ? 'in these days' : 'yet'}.</p>
        : (
          <div className="ops-wrap">
            <table className="ops-t waste-t">
              <thead>
                <tr><th>#</th><th>Date</th><th className="grow">Item</th><th>Quantity</th><th>Consumed by</th><th>Made by</th><th>Recorded</th><th className="x"><span className="sr-only">Correct</span></th></tr>
              </thead>
              <tbody>
                {log.data.map(e => (
                  <tr key={e.id} id={`waste-${e.id}`} className={e.corrected_by_id ? 'sub' : undefined}>
                    <td className="id">#{e.id}</td>
                    <td className="day">{shortDay(e.day)}</td>
                    <td className="item">
                      <b>{e.item}</b>
                      {e.corrects_id && <> <a className="pill" href={`#waste-${e.corrects_id}`}>corrects #{e.corrects_id}</a></>}
                      {e.corrected_by_id && <> <a className="pill warn" href={`#waste-${e.corrected_by_id}`}>corrected by #{e.corrected_by_id}</a></>}
                    </td>
                    <td data-label="Quantity">{e.quantity}</td>
                    <td data-label="Consumed by">{e.consumed_by || '—'}</td>
                    <td data-label="Made by">{e.made_by || '—'}</td>
                    <td className="by">{e.recorded_by}, {formatDateTime(e.created_at)}</td>
                    <td className="x">
                      {!e.corrected_by_id && <button type="button" className="btn ghost" onClick={() => correct(e)}>Correct this</button>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
    </div>
  );
}
