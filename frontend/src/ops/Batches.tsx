// "Made a batch": a made item's recipe lines out of stock, the actual yield in. Admin and owner,
// so no prices anywhere here. Used on the recipe page and in the daily sheet's "Batches made".

import { useState } from 'react';
import { describeApiError } from '../utils/apiError';
import { parseQty } from '../utils/countQuantity';
import { formatTime } from '../utils/formatDateTime';
import { entryUnit, showQuantity } from '../utils/purchaseSheet';
import { useBatches, useMadeItems, useMakeBatch } from './api';
import type { MadeItem } from './api';

/** Number of batches and the actual yield, with the expected yield worked out beside it. */
function BatchForm({ item, onDone }: { item: MadeItem; onDone: () => void }) {
  const make = useMakeBatch();
  const [batchesText, setBatchesText] = useState('1');
  const [yieldText, setYieldText] = useState('');
  const [error, setError] = useState<string | null>(null);
  const { label, factor } = entryUnit(item.unit);

  const batches = parseQty(batchesText);
  const expected = batches === null ? null : batches * Number(item.yield_per_batch);
  const typed = yieldText.trim() === '' ? null : parseQty(yieldText);
  const actual = typed === null ? expected : typed * factor;
  const loss = expected !== null && actual !== null && actual < expected ? expected - actual : 0;
  const valid = batches !== null && batches > 0 && actual !== null && actual >= 0 && (yieldText.trim() === '' || typed !== null);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!valid) return;
    setError(null);
    try {
      await make.mutateAsync({ made_item_id: item.id, batches: batches!, ...(typed === null ? {} : { actual_yield: actual! }) });
      onDone();
    } catch (e) {
      setError(describeApiError(e));
    }
  };

  return (
    <form className="ops-batch" onSubmit={submit} aria-label={`Made a batch of ${item.name}`}>
      <label>
        Batches
        <input inputMode="decimal" value={batchesText} onChange={e => setBatchesText(e.target.value)} autoFocus />
      </label>
      <label>
        Actual yield ({label})
        <input
          inputMode="decimal"
          value={yieldText}
          placeholder={expected === null ? '' : String(Math.round((expected / factor) * 1000) / 1000)}
          onChange={e => setYieldText(e.target.value)}
        />
      </label>
      <p className="muted wide">
        {expected === null
          ? 'Type how many batches.'
          : <>{batchesText.trim()} × {showQuantity(item.yield_per_batch, item.unit)} = <b>{showQuantity(expected, item.unit)}</b> expected</>}
        {loss > 0 && <> · <span className="err">yield loss {showQuantity(loss, item.unit)}</span></>}
      </p>
      <p className="muted wide">Takes the recipe&apos;s ingredients × batches out of stock and puts the yield into {item.name}.</p>
      {error && <p role="alert" className="err wide">{error}</p>}
      <div className="wide">
        <button type="submit" className="btn" disabled={!valid || make.isPending}>{make.isPending ? 'Saving…' : 'Record batch'}</button>{' '}
        <button type="button" className="btn ghost" onClick={onDone}>Cancel</button>
      </div>
    </form>
  );
}

/** The recipe page's action. Nothing until the recipe is saved. */
export function MadeBatchButton({ itemId }: { itemId: number }) {
  const { data = [] } = useMadeItems();
  const [open, setOpen] = useState(false);
  const [done, setDone] = useState(false);
  const item = data.find(i => i.id === itemId);
  if (!item) return null;
  return open
    ? <BatchForm item={item} onDone={() => { setOpen(false); setDone(true); }} />
    : (
      <p>
        <button type="button" className="btn ghost" onClick={() => { setOpen(true); setDone(false); }}>Made a batch</button>
        {done && <span className="muted"> Recorded. It shows on today&apos;s daily sheet.</span>}
      </p>
    );
}

/** The daily sheet's "Batches made": that day's batches, and (today) the action for any made item. */
export function DayBatches({ date, editable }: { date?: string; editable: boolean }) {
  const { data: batches = [] } = useBatches(date);
  const { data: made = [] } = useMadeItems();
  const [picked, setPicked] = useState<MadeItem | null>(null);
  if (!editable && batches.length === 0) return null;

  return (
    <section className="ops-batches" aria-labelledby="batches-h">
      <h2 id="batches-h">Batches made</h2>
      {editable && made.length > 0 && (
        picked
          ? <BatchForm key={picked.id} item={picked} onDone={() => setPicked(null)} />
          : (
            <div className="chips" role="group" aria-label="Made a batch of">
              <span className="muted">Made a batch of</span>
              {made.map(m => <button key={m.id} type="button" className="chip" onClick={() => setPicked(m)}>{m.name}</button>)}
            </div>
          )
      )}
      {batches.length > 0 && (
        <div className="ops-wrap">
          <table className="ops-t">
            <thead>
              <tr>
                <th>Made</th><th className="n">Batches</th><th className="n">Expected</th><th className="n">Actual</th>
                <th className="n">Yield loss</th><th>Ingredients out</th><th>By</th>
              </tr>
            </thead>
            <tbody>
              {batches.map(b => (
                <tr key={b.id}>
                  <td>{b.name}</td>
                  <td className="n">{Number(b.batches)}</td>
                  <td className="n">{showQuantity(b.expected_yield, b.unit)}</td>
                  <td className="n">{showQuantity(b.actual_yield, b.unit)}</td>
                  <td className={`n${Number(b.yield_loss) > 0 ? ' up' : ''}`}>{Number(b.yield_loss) > 0 ? showQuantity(b.yield_loss, b.unit) : '—'}</td>
                  <td className="lines">{b.lines.map(l => `${l.name} ${showQuantity(l.quantity, l.unit)}`).join(', ') || '—'}</td>
                  <td>{b.recorded_by} <span className="src">{formatTime(b.created_at)}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
