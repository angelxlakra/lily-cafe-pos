// A price as typed with its normalized rate beside it, and the owner's MRP box. Shared by
// the Inventory and recipe pages so an MRP typed on one shows on the other.

import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { inventoryApi } from '../api/inventory';
import { costingKeys } from '../hooks/useCosting';
import { inventoryKeys } from '../hooks/useInventory';
import { describeApiError } from '../utils/apiError';
import type { InventoryItem } from '../types/inventory';
import { editText, itemMrp, parseTyped, type ShownPrice } from './packPrice';

/** "₹58 / 400 g" with "₹145 / kg" under it, when that reads differently. */
export function PriceText({ shown, empty = '—' }: { shown: ShownPrice | null; empty?: React.ReactNode }) {
  if (!shown) return <>{empty}</>;
  return <>{shown.typed}{shown.rate && <span className="src">{shown.rate}</span>}</>;
}

export function useSetMrp() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, mrp }: { id: number; mrp: { price: number; pack_quantity: number; pack_unit: string } | null }) =>
      inventoryApi.updateItem(id, { mrp }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: inventoryKeys.all });
      queryClient.invalidateQueries({ queryKey: costingKeys.all });
    },
  });
}

/** The MRP printed on the pack. The owner types it ("65 / 400 g"); everyone else reads it. */
export function MrpCell({ item, editable, tapToEditMobile = false }: { item: InventoryItem; editable: boolean; tapToEditMobile?: boolean }) {
  const shown = itemMrp(item);
  const saved = editText(item.mrp, item.unit);
  const [value, setValue] = useState(saved);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const setMrp = useSetMrp();
  if (!editable) return <PriceText shown={shown} />;
  const commit = () => {
    const typed = value.trim();
    if (typed === saved) { setError(null); setEditing(false); return; }
    const pack = typed === '' ? null : parseTyped(typed, item.unit);
    if (typed !== '' && !pack) { setError('Type it like ₹65 / 400 g'); return; }
    setError(null);
    setEditing(false);
    setMrp.mutate(
      { id: item.id, mrp: pack && { price: pack.price, pack_quantity: pack.quantity, pack_unit: pack.unit } },
      { onError: e => { setError(describeApiError(e)); setEditing(true); } },
    );
  };
  const editor = (autoFocus: boolean) => (
    <div className="mrp-editor">
      <div className="mrp-editor-row">
        <input
          className="cell-in num"
          aria-label={`MRP for ${item.name}`}
          aria-invalid={!!error}
          value={value}
          placeholder="e.g. 65 / 400 g"
          enterKeyHint="done"
          autoFocus={autoFocus}
          onChange={event => setValue(event.target.value)}
          onBlur={commit}
          onKeyDown={event => { if (event.key === 'Enter') event.currentTarget.blur(); }}
        />
        {tapToEditMobile && (
          <button
            type="button"
            className="btn ghost mrp-done-btn"
            onPointerDown={e => e.preventDefault()}
            onClick={commit}
          >
            Done
          </button>
        )}
      </div>
      {error ? <span className="err" role="alert">{error}</span> : shown?.rate && <span className="src">{shown.rate}</span>}
    </div>
  );

  if (!tapToEditMobile) {
    return (
      <>
        <input
          className="cell-in num"
          aria-label={`MRP for ${item.name}`}
          aria-invalid={!!error}
          value={value}
          placeholder="no MRP"
          enterKeyHint="done"
          onChange={event => setValue(event.target.value)}
          onBlur={commit}
          onKeyDown={event => { if (event.key === 'Enter') event.currentTarget.blur(); }}
        />
        {error ? <span className="err" role="alert">{error}</span> : shown?.rate && <span className="src">{shown.rate}</span>}
      </>
    );
  }

  return (
    <>
      <div className="mrp-desktop">
        <input
          className="cell-in num"
          aria-label={`MRP for ${item.name}`}
          aria-invalid={!!error}
          value={value}
          placeholder="no MRP"
          enterKeyHint="done"
          onChange={event => setValue(event.target.value)}
          onBlur={commit}
          onKeyDown={event => { if (event.key === 'Enter') event.currentTarget.blur(); }}
        />
        {error ? <span className="err" role="alert">{error}</span> : shown?.rate && <span className="src">{shown.rate}</span>}
      </div>
      <div className="mrp-mobile">
        {editing ? editor(true) : (
          <button
            type="button"
            className={`mrp-tap${shown ? '' : ' empty'}`}
            onClick={() => setEditing(true)}
          >
            <span className="mrp-tap-val">
              {shown ? (
                <>
                  <span>MRP {shown.typed}</span>
                  {shown.rate && <span className="muted"> ({shown.rate})</span>}
                </>
              ) : '+ Add MRP'}
            </span>
            {shown && <span className="mrp-tap-act">Edit</span>}
          </button>
        )}
      </div>
    </>
  );
}
