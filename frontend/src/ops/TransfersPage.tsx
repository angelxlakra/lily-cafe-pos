/**
 * Transfers, Lily Cafe → Mary's Kitchen. Lily sends (stock out now, at Lily's price today);
 * Mary's confirms what arrived and may change the quantity. Both sides see the same log.
 */

import { useUnsavedChanges } from '../hooks/useUnsavedChanges';
import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import apiClient from '../api/client';
import { inventoryApi } from '../api/inventory';
import LoadingSpinner from '../components/LoadingSpinner';
import { useAuth } from '../hooks/useAuth';
import { describeApiError } from '../utils/apiError';
import { rupees } from '../utils/costing';
import { formatDateTime } from '../utils/formatDateTime';
import { trim } from '../utils/purchaseSheet';

type Num = number | string;
interface Transfer {
  id: number; name: string; unit: string; unit_price: Num | null;
  quantity_sent: Num; quantity_received: Num | null; status: 'sent' | 'received' | 'adjusted';
  note: string | null; receive_note: string | null;
  sent_by: string; sent_at: string; received_by: string | null; received_at: string | null;
}

const STATUS = { sent: ['on its way', 'warn'], received: ['received', ''], adjusted: ['received, quantity changed', 'warn'] } as const;

/** "5 kg × ₹40 = ₹200": what the stock is worth at the price it was sent at. */
const worth = (qty: Num, t: Transfer) =>
  t.unit_price == null ? 'no Lily price' : `${trim(Number(qty))} ${t.unit} × ${rupees(t.unit_price)} = ${rupees(Number(qty) * Number(t.unit_price))}`;

function SendForm() {
  const qc = useQueryClient();
  const [itemId, setItemId] = useState('');
  const [qty, setQty] = useState('');
  const [note, setNote] = useState('');
  useUnsavedChanges(qty !== '' || note.trim() !== '');
  const items = useQuery({ queryKey: ['transfer-items'], queryFn: () => inventoryApi.getItems({ is_active: true }) });
  const chosen = items.data?.items.find(i => String(i.id) === itemId);
  const send = useMutation({
    mutationFn: () => apiClient.post<Transfer>('/marys/transfers', { item_id: Number(itemId), quantity: Number(qty), note: note.trim() || null }).then(r => r.data),
    onSuccess: () => { setQty(''); setNote(''); qc.invalidateQueries({ queryKey: ['transfers'] }); qc.invalidateQueries({ queryKey: ['transfer-items'] }); },
  });
  return (
    <form className="waste-form" onSubmit={e => { e.preventDefault(); send.mutate(); }}>
      <h2>Send to Mary's Kitchen</h2>
      <p className="muted">Stock leaves Lily now. Mary's gets it at Lily's price today; the first time an item goes, Mary's gets its own copy of it.</p>
      <div className="waste-fields">
        <label className="wide">Item
          <select required value={itemId} onChange={e => { send.reset(); setItemId(e.target.value); }}>
            <option value="">Choose an item…</option>
            {items.data?.items.map(i => (
              <option key={i.id} value={i.id}>{i.name}{i.brand ? ` (${i.brand})` : ''}, {trim(Number(i.current_quantity))} {i.unit} in stock</option>
            ))}
          </select>
        </label>
        <label>Quantity{chosen ? ` (${chosen.unit})` : ''}<input required type="number" inputMode="decimal" min={0.01} max={chosen ? Number(chosen.current_quantity) : undefined} step={0.01} value={qty} onChange={e => { send.reset(); setQty(e.target.value); }} /></label>
        <label>Note<input maxLength={300} value={note} onChange={e => setNote(e.target.value)} placeholder="Sent with Raju" /></label>
      </div>
      {send.isError && <p role="alert" className="err">{describeApiError(send.error)}</p>}
      <div className="ops-actions">
        <button type="submit" className="btn" disabled={send.isPending}>{send.isPending ? 'Sending…' : 'Send'}</button>
        {send.isSuccess && <span className="muted" role="status">Sent #{send.data.id}: {worth(send.data.quantity_sent, send.data)}.</span>}
      </div>
    </form>
  );
}

function ReceiveCell({ t }: { t: Transfer }) {
  const qc = useQueryClient();
  const [qty, setQty] = useState(String(Number(t.quantity_sent)));
  const [note, setNote] = useState('');
  const changed = Number(qty) !== Number(t.quantity_sent);
  useUnsavedChanges(changed || note.trim() !== '');
  const receive = useMutation({
    mutationFn: () => apiClient.post(`/marys/transfers/${t.id}/receive`, { quantity: Number(qty), note: note.trim() || null }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['transfers'] }),
  });
  return (
    <form className="recv" onSubmit={e => { e.preventDefault(); receive.mutate(); }}>
      <label>Arrived ({t.unit})<input required type="number" inputMode="decimal" min={0} max={Number(t.quantity_sent)} step={0.01} value={qty} onChange={e => setQty(e.target.value)} /></label>
      {changed && <label>What happened<input required maxLength={300} value={note} onChange={e => setNote(e.target.value)} placeholder="1 kg short" /></label>}
      <button type="submit" className="btn" disabled={receive.isPending}>{receive.isPending ? 'Saving…' : 'Received'}</button>
      {receive.isError && <span role="alert" className="err">{describeApiError(receive.error)}</span>}
    </form>
  );
}

export default function TransfersPage() {
  const { branch } = useAuth();
  const marys = branch === 'mk';
  const log = useQuery({ queryKey: ['transfers'], queryFn: () => apiClient.get<Transfer[]>('/marys/transfers').then(r => r.data) });
  return (
    <div className="waste transfers">
      <h1>Transfers</h1>
      <p className="muted">
        {marys ? "What Lily Cafe sent. Check what arrived and tap Received; change the quantity if it's short." : "Stock sent to Mary's Kitchen, and what Mary's confirmed it received."}
      </p>
      {!marys && <SendForm />}
      {log.isLoading ? <p className="muted"><LoadingSpinner /> Loading…</p>
        : log.isError ? <p role="alert" className="err">{describeApiError(log.error)}</p>
        : !log.data?.length ? <p className="muted">Nothing sent yet.</p>
        : (
          <div className="ops-wrap">
            <table className="ops-t waste-t">
              <thead><tr><th>#</th><th className="grow">Item</th><th>Sent</th><th>Received</th><th>Status</th></tr></thead>
              <tbody>
                {log.data.map(t => (
                  <tr key={t.id}>
                    <td className="id">#{t.id}</td>
                    <td className="item">
                      <b>{t.name}</b>
                      <span className="src">{t.sent_by}, {formatDateTime(t.sent_at)}{t.note ? ` · ${t.note}` : ''}</span>
                    </td>
                    <td data-label="Sent">{worth(t.quantity_sent, t)}</td>
                    <td data-label="Received">
                      {t.status === 'sent'
                        ? (marys ? <ReceiveCell t={t} /> : <span className="muted">not yet</span>)
                        : <>{worth(t.quantity_received!, t)}<span className="src">{t.received_by}, {formatDateTime(t.received_at!)}{t.receive_note ? ` · ${t.receive_note}` : ''}</span></>}
                    </td>
                    <td data-label="Status"><span className={`pill ${STATUS[t.status][1]}`}>{STATUS[t.status][0]}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
    </div>
  );
}
