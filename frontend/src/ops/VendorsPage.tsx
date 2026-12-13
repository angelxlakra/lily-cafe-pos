/**
 * Vendors, owner only: who items are bought from, their phone and notes, and
 * the order message each one gets from the Order page. Deleting archives:
 * past purchases keep the name, pickers drop the vendor. Admin still adds a
 * vendor by name from the daily sheet. See docs/INVENTORY_PLAN.md, item 4.
 */

import { useWarnIfEdited } from '../hooks/useUnsavedChanges';
import { useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import LoadingSpinner from '../components/LoadingSpinner';
import { inventoryApi } from '../api/inventory';
import { describeApiError } from '../utils/apiError';
import { toast } from '../utils/toast';
import { DEFAULT_TEMPLATE, PLACEHOLDERS, expandTemplate, type OrderLine } from '../utils/orderMessage';
import type { Vendor } from '../types/inventory';
import OpsConfirm from './OpsConfirm';

const VENDORS_KEY = ['inventory', 'vendors'];

/** What the preview shows: two lines with a quantity, one yes/no item. */
const SAMPLE_LINES: OrderLine[] = [
  { name: 'Onion', unit: 'kg', quantity: 5 },
  { name: 'Hot sauce', unit: 'bottle', quantity: 3 },
  { name: 'Coriander', unit: 'yes/no', quantity: null },
];

export default function VendorsPage() {
  const { data: vendors = [], isLoading, error } = useQuery({ queryKey: VENDORS_KEY, queryFn: inventoryApi.getVendors });
  // 'new' = the add form; a number = that vendor's edit form.
  const [editing, setEditing] = useState<number | 'new' | null>(null);
  const [deleting, setDeleting] = useState<Vendor | null>(null);
  const queryClient = useQueryClient();

  if (isLoading) return <p className="muted"><LoadingSpinner /> Loading…</p>;
  if (error) return <p role="alert" className="err">{describeApiError(error)}</p>;

  const remove = async (vendor: Vendor) => {
    setDeleting(null);
    try {
      await inventoryApi.deleteVendor(vendor.id);
      await queryClient.invalidateQueries({ queryKey: ['inventory'] });
      toast.success(`${vendor.name} deleted`);
    } catch (e) {
      toast.error(describeApiError(e));
    }
  };

  return (
    <div className="ops-order ops-vendors">
      <div className="top">
        <div>
          <h1>Vendors</h1>
          <p className="muted">Who you buy from, and the message each one gets from Vendor orders.</p>
        </div>
        {editing !== 'new' && <button type="button" className="btn" onClick={() => setEditing('new')}>Add vendor</button>}
      </div>

      {editing === 'new' && <VendorForm vendors={vendors} onDone={() => setEditing(null)} />}
      {vendors.length === 0 && editing !== 'new' && <p>No vendors yet. Add one here, or type a new one on the daily sheet.</p>}

      {vendors.map(vendor => (
        <section key={vendor.id} className="ops-approve" aria-label={vendor.name}>
          {editing === vendor.id ? (
            <VendorForm vendor={vendor} vendors={vendors} onDone={() => setEditing(null)} />
          ) : (
            <div className="chg">
              <div className="top">
                <div>
                  <h2 id={`vendor-${vendor.id}`}>{vendor.name}</h2>
                  <p className="muted">
                    {[vendor.phone ?? 'No phone', vendor.on_morning_run ? 'Morning run' : 'Delivers to us', vendor.message_template ? 'Own message' : 'Default message'].join(' · ')}
                  </p>
                  {vendor.notes && <p className="notes">{vendor.notes}</p>}
                </div>
                <div className="acts">
                  <button type="button" className="btn ghost" onClick={() => setEditing(vendor.id)} aria-label={`Edit ${vendor.name}`}>Edit</button>
                  <button type="button" className="text-btn bad" onClick={() => setDeleting(vendor)} aria-label={`Delete ${vendor.name}`}>Delete</button>
                </div>
              </div>
            </div>
          )}
        </section>
      ))}

      <OpsConfirm
        open={deleting !== null}
        title={`Delete ${deleting?.name}?`}
        message="Past purchases keep the name. Items bought from them go back to Unassigned in Vendor orders. Typing the name again on the daily sheet brings them back."
        confirmText="Delete vendor"
        cancelText="Keep"
        onClose={() => setDeleting(null)}
        onConfirm={() => deleting && remove(deleting)}
      />
    </div>
  );
}

function VendorForm({ vendor, vendors, onDone }: { vendor?: Vendor; vendors: Vendor[]; onDone: () => void }) {
  const queryClient = useQueryClient();
  const [name, setName] = useState(vendor?.name ?? '');
  const [phone, setPhone] = useState(vendor?.phone ?? '');
  const [notes, setNotes] = useState(vendor?.notes ?? '');
  const [template, setTemplate] = useState(vendor?.message_template ?? '');
  const [onRun, setOnRun] = useState(vendor?.on_morning_run ?? false);
  useWarnIfEdited([name, phone, notes, template, onRun]);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const templateRef = useRef<HTMLTextAreaElement>(null);
  const id = vendor?.id ?? 'new';

  const trimmed = name.trim();
  const twin = vendors.find(v => v.id !== vendor?.id && v.name.toLowerCase() === trimmed.toLowerCase());
  const noItems = template.trim() !== '' && !template.includes('{items}');
  const preview = expandTemplate(template, { vendor: trimmed || 'Vendor', date: new Date(), lines: SAMPLE_LINES });

  /** Put a placeholder where the cursor is, so nobody has to type braces. */
  const insert = (placeholder: string) => {
    const box = templateRef.current;
    const base = template.trim() ? template : DEFAULT_TEMPLATE;
    const at = box && template.trim() ? box.selectionStart : base.length;
    const next = base.slice(0, at) + placeholder + base.slice(at);
    setTemplate(next);
    requestAnimationFrame(() => {
      box?.focus();
      box?.setSelectionRange(at + placeholder.length, at + placeholder.length);
    });
  };

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!trimmed || twin || noItems) return;
    setSaving(true);
    setProblem(null);
    const fields = { phone: phone.trim() || null, notes: notes.trim() || null, message_template: template.trim() || null, on_morning_run: onRun };
    try {
      if (vendor) await inventoryApi.updateVendor(vendor.id, { name: trimmed, ...fields });
      else await inventoryApi.createVendor(trimmed, fields);
      await queryClient.invalidateQueries({ queryKey: VENDORS_KEY });
      toast.success(vendor ? `${trimmed} saved` : `${trimmed} added`);
      onDone();
    } catch (e) {
      setProblem(describeApiError(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <form className="chg ops-vendor-form" onSubmit={save} aria-label={vendor ? `Edit ${vendor.name}` : 'Add a vendor'}>
      <div className="fields">
        <label>
          Name
          <input value={name} onChange={e => setName(e.target.value)} maxLength={100} required autoFocus={!vendor} />
          {twin && <span className="err">There is already a vendor called {twin.name}. Edit that one instead.</span>}
        </label>
        <label>
          Phone
          <input value={phone} onChange={e => setPhone(e.target.value)} maxLength={30} inputMode="tel" autoComplete="off" />
        </label>
        <label className="wide">
          Notes
          <input value={notes} onChange={e => setNotes(e.target.value)} maxLength={500} placeholder="e.g. cash only, closed Sundays" />
        </label>
        <div className="wide">
          <div className="seg" role="group" aria-label="How their goods reach us">
            <button type="button" aria-pressed={!onRun} onClick={() => setOnRun(false)}>Delivers to us</button>
            <button type="button" aria-pressed={onRun} onClick={() => setOnRun(true)}>Morning run</button>
          </div>
          <p className="muted">
            {onRun
              ? 'We buy from them on the morning run. Vendor orders can send their items to it, split between Lily and Mary\'s.'
              : 'They bring the order to Lily. Vendor orders writes their message.'}
          </p>
        </div>
      </div>

      <div className="tpl">
        <div className="tpl-edit">
          <label htmlFor={`tpl-${id}`}>Order message</label>
          <textarea
            id={`tpl-${id}`} ref={templateRef} rows={5} maxLength={1000}
            value={template} onChange={e => setTemplate(e.target.value)}
            placeholder={DEFAULT_TEMPLATE}
            aria-describedby={`tpl-help-${id}`}
          />
          <div className="chips" role="group" aria-label="Insert a placeholder">
            {PLACEHOLDERS.map(p => <button key={p} type="button" className="chip" onClick={() => insert(p)}>{p}</button>)}
          </div>
          <p id={`tpl-help-${id}`} className="muted">
            {'{vendor}'} is the name, {'{date}'} today&apos;s date, {'{items}'} one line per item, {'{greeting}'} good morning or evening.
            Leave it empty for the default message.
          </p>
          {noItems && <span className="err">Add {'{items}'} where the order lines should go.</span>}
        </div>
        <div className="tpl-preview">
          <span className="muted">Preview, with sample items</span>
          <div className="ops-msg"><pre aria-live="polite" aria-label="Message preview">{preview}</pre></div>
        </div>
      </div>

      {problem && <p role="alert" className="err">{problem}</p>}
      <div className="acts">
        <button type="submit" className="btn" disabled={saving || !trimmed || !!twin || noItems}>
          {saving ? 'Saving…' : vendor ? 'Save' : 'Add vendor'}
        </button>
        <button type="button" className="btn ghost" onClick={onDone} disabled={saving}>Cancel</button>
      </div>
    </form>
  );
}
