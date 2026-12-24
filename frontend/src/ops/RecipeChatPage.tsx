import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import axios from 'axios';
import { PencilSimple, Plus, X } from '@phosphor-icons/react';
import { inventoryApi } from '../api/inventory';
import ConfirmDialog from '../components/ConfirmDialog';
import { useCreateItem, useInventoryItems, useUpdateItem } from '../hooks/useInventory';
import { useUnsavedChanges } from '../hooks/useUnsavedChanges';
import { describeApiError } from '../utils/apiError';
import { rupees } from '../utils/costing';
import { toast } from '../utils/toast';
import type { CostBreakdown, DishCostingIn, OverheadKind } from '../types/costing';
import { useDishRecipe, useMadeRecipe, useOverview, useRecipePreview, useSaveRecipe, useSetBrand } from './api';
import AiWorking from './AiWorking';
import type { ChatHandOff } from './RecipePage';
import { recipeChatApi, type ChatDraft, type ChatLine, type KindHint, type SessionState, type SessionSummary, type TurnResult } from './recipeChat';

const KINDS: OverheadKind[] = ['packaging', 'labour', 'fixed', 'wastage'];
const UNITS = ['g', 'kg', 'ml', 'L', 'pcs'];
const EXAMPLE = 'Chicken bao, 4 piece banta hai. 150 gram chicken, ek chammach sugar, 2 pyaaz, Cajun masala 10 g…\n\nYou can write several dishes at once; each gets its own card.';

interface Saved { path: string; name: string }
interface Undo { label: string; restore: () => void }
interface NewItem { id: number; name: string }
interface Ask { title: string; message: string; confirmText: string; onConfirm: () => void }

const newSessionId = () => crypto.randomUUID().replace(/-/g, '');

/** A line nothing more is needed for: item chosen and confirmed, amount and unit known, no question. */
const isSettled = (l: ChatLine) => l.item_id != null && !l.question && l.quantity != null && !!l.unit && l.status !== 'check';

/** "3 to do", "Ready" or "Saved": the badge on a card's tab. Counts lines (and the dish and batch), not questions, so a line is never counted twice. */
function badge(card: ChatDraft): { text: string; tone: 'ok' | 'warn' } {
  if (card.saved) return { text: 'Saved ✓', tone: 'ok' };
  if (card.handed_off) return { text: 'In recipe page', tone: 'ok' };
  if (card.ready) return { text: 'Ready', tone: 'ok' };
  const todo = card.lines.filter(l => !isSettled(l)).length + (card.subject.status !== 'ok' ? 1 : 0) + (card.batch_question ? 1 : 0);
  return { text: todo > 0 ? `${todo} to do` : 'Needs a look', tone: 'warn' };
}

const isLeft = (c: ChatDraft) => !c.saved && !c.handed_off && c.lines.length > 0;
const when = (iso: string) => new Date(iso.endsWith('Z') ? iso : `${iso}Z`).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });

/** Her unfinished recipe chats, so she can pick one up where she left it. A delete waits a few seconds so it can be undone. */
function Recent({ onPick, onDelete }: { onPick: (id: string) => void; onDelete: (id: string) => void }) {
  const [rows, setRows] = useState<SessionSummary[] | null>(null);
  const [gone, setGone] = useState<{ row: SessionSummary; at: number } | null>(null);
  const goneRef = useRef(gone);
  goneRef.current = gone;
  const deleteRef = useRef(onDelete);
  deleteRef.current = onDelete;
  useEffect(() => { recipeChatApi.sessions().then(setRows).catch(() => setRows([])); }, []);
  // The delete really happens after the undo window, or when she leaves this list.
  useEffect(() => {
    if (!gone) return;
    const timer = setTimeout(() => { deleteRef.current(gone.row.id); setGone(null); }, 6000);
    return () => clearTimeout(timer);
  }, [gone]);
  useEffect(() => () => { if (goneRef.current) deleteRef.current(goneRef.current.row.id); }, []);

  if (!rows || (rows.length === 0 && !gone)) return null;
  const remove = (r: SessionSummary) => {
    if (gone) onDelete(gone.row.id);
    setGone({ row: r, at: rows.indexOf(r) });
    setRows(rows.filter(x => x.id !== r.id));
  };
  const undo = () => {
    if (!gone) return;
    const next = [...rows];
    next.splice(Math.min(gone.at, next.length), 0, gone.row);
    setRows(next); setGone(null);
  };
  return (
    <section className="rc-card" aria-label="Unfinished recipe chats">
      <b>Pick up where you left off</b>
      {gone && (
        <div className="rc-undo" role="status">
          <span>Deleted the chat about {gone.row.recipes.join(', ') || 'an untitled recipe'}.</span>
          <button type="button" className="chip" onClick={undo}>Undo</button>
        </div>
      )}
      <ul className="rc-lines">
        {rows.map(r => {
          const todo = r.todo ?? [];
          const done = r.recipes.filter(n => !todo.includes(n));
          return (
            <li key={r.id} className="rc-recent">
              <button type="button" className="rc-recent-open" onClick={() => onPick(r.id)}>
                <b>{todo.length > 0 ? todo.join(', ') : r.recipes.join(', ') || 'Untitled'}</b>
                <span className="muted">
                  {r.left} still to do{todo.length > 0 && done.length > 0 ? ` · done: ${done.join(', ')}` : ''}
                  {r.updated_at ? ` · ${when(r.updated_at)}` : ''}
                </span>
              </button>
              <button type="button" className="rc-x" aria-label={`Delete the chat about ${r.recipes.join(', ')}`} onClick={() => remove(r)}><X size={18} /></button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export default function RecipeChatPage() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const sessionId = params.get('s');
  const [cards, setCards] = useState<ChatDraft[]>([]);
  const cardsRef = useRef(cards);
  cardsRef.current = cards;
  const [activeKey, setActiveKey] = useState<string | null>(null);
  const [savedAs, setSavedAs] = useState<Record<string, Saved>>({});
  const [hint, setHint] = useState<KindHint | null>(null);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  // The input is a floating box opened on demand; it opens by itself only when there is nothing on the page yet.
  const [open, setOpen] = useState(!sessionId);
  const [thinking, setThinking] = useState(false);
  const newest = useRef<Record<string, number>>({});
  const turnAbort = useRef<AbortController | null>(null);
  // The last removal, kept so one tap brings it back. Cleared by the next edit.
  const [undo, setUndo] = useState<Undo | null>(null);
  const [ask, setAsk] = useState<Ask | null>(null);
  const retireItem = useUpdateItem();

  // Saved conversation: loaded from the server, written back a moment after every change.
  const [loaded, setLoaded] = useState(!sessionId);
  const version = useRef<number | null>(null);
  const [pending, setPending] = useState(false);
  const [saveFailed, setSaveFailed] = useState(false);
  const [conflict, setConflict] = useState(false);
  const dirty = useRef(false);
  // An id this page made itself: nothing on the server to load yet.
  const madeHere = useRef<string | null>(null);

  const active = cards.find(c => c.key === activeKey) ?? null;
  const left = cards.filter(isLeft).length;
  const snapshot = (): SessionState => ({ cards, activeKey, hint, saved: savedAs });

  useEffect(() => {
    if (!sessionId || sessionId === madeHere.current) return;
    let live = true;
    recipeChatApi.session(sessionId).then(
      row => {
        if (!live) return;
        version.current = row.version;
        setCards(row.state.cards ?? []); setActiveKey(row.state.activeKey ?? row.state.cards?.[0]?.key ?? null);
        setHint(row.state.hint ?? null); setSavedAs(row.state.saved ?? {});
        setOpen((row.state.cards ?? []).length === 0); setLoaded(true);
      },
      e => { if (live) { setError(describeApiError(e)); setParams({}, { replace: true }); setLoaded(true); setOpen(true); } },
    );
    return () => { live = false; };
    // Only when the id in the address changes, not on our own saves.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId]);

  /** Write the conversation now. Returns whether it was saved. */
  const saveNow = async (state: SessionState, id: string): Promise<boolean> => {
    try {
      const saved = await recipeChatApi.saveSession(id, state, version.current);
      version.current = saved.version;
      setSaveFailed(false); setConflict(false);
      return true;
    } catch (e) {
      const status = (e as { response?: { status?: number } })?.response?.status;
      if (status === 409) setConflict(true); else setSaveFailed(true);
      return false;
    }
  };

  // Autosave: a moment after the last change, once the first cards exist.
  useEffect(() => {
    if (!loaded || !sessionId || cards.length === 0 || conflict) return;
    if (!dirty.current) { dirty.current = true; return; } // the load itself isn't a change
    setPending(true);
    const timer = setTimeout(() => { void saveNow(snapshot(), sessionId).finally(() => setPending(false)); }, 700);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cards, activeKey, hint, savedAs, sessionId]);

  // Warn only when the conversation could not be kept: a failed or unfinished save.
  useUnsavedChanges((saveFailed || pending) && left > 0, `${left} ${left === 1 ? 'dish is' : 'dishes are'} still left to work on, and this chat could not be saved. Changes will be lost.`);

  /** Put the server's cards into the stack: same key replaces, a new key is added at the end. */
  const apply = (result: TurnResult) => {
    setCards(current => {
      const next = [...current];
      for (const d of result.drafts) {
        const at = next.findIndex(c => c.key === d.key);
        if (at >= 0) next[at] = d; else next.push(d);
      }
      return next;
    });
    if (result.focus_key) setActiveKey(result.focus_key);
    setMessage(result.message);
    // The first cards start a saved conversation, named in the address so Back and a refresh return to it.
    if (!sessionId && result.drafts.length > 0) {
      dirty.current = true;
      madeHere.current = newSessionId();
      setParams({ s: madeHere.current }, { replace: true });
    }
  };

  /** Ask the server. A re-check only lands if no newer one for the same card has been sent since. */
  const run = async (body: { text: string; active: ChatDraft | null; hint: KindHint | null }, signal?: AbortSignal) => {
    const slot = body.active?.key ?? '';
    const mine = (newest.current[slot] = (newest.current[slot] ?? 0) + 1);
    setBusy(true); setError(null);
    try {
      const result = await recipeChatApi.turn({ text: body.text, kind_hint: body.hint, active: body.active }, signal);
      if (body.text || mine === newest.current[slot]) apply(result);
      return result;
    } catch (e) {
      // A cancel is her choice, not an error.
      if (!axios.isCancel(e)) setError(describeApiError(e));
      return null;
    } finally {
      setBusy(false);
    }
  };

  const send = async () => {
    if (!text.trim() || busy) return;
    setOpen(false);
    setThinking(true);
    turnAbort.current = new AbortController();
    const result = await run({ text, active, hint }, turnAbort.current.signal);
    turnAbort.current = null;
    setThinking(false);
    // On an error or a cancel keep her words and reopen the box so she can retry.
    if (result) { setText(''); setUndo(null); } else setOpen(true);
  };
  useEffect(() => {
    if (!open) return;
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('keydown', esc);
    return () => document.removeEventListener('keydown', esc);
  }, [open]);

  /** An edit by hand: show it at once, then have the server re-check everything it touches. */
  const edit = (next: ChatDraft, nextHint: KindHint | null = hint) => {
    setUndo(null);
    setCards(current => current.map(c => (c.key === next.key ? next : c)));
    void run({ text: '', active: next, hint: nextHint });
  };
  const patchLine = (key: string, patch: Partial<ChatLine>) => active && edit({ ...active, lines: active.lines.map(l => (l.key === key ? { ...l, ...patch } : l)) });

  /** Take a line out, keeping it so Undo puts it back where it was (into the card as it is by then). */
  const removeLine = (card: ChatDraft, line: ChatLine) => {
    const at = card.lines.findIndex(l => l.key === line.key);
    edit({ ...card, lines: card.lines.filter(l => l.key !== line.key) });
    setUndo({
      label: `Removed “${line.heard}”`,
      restore: () => {
        const now = cardsRef.current.find(c => c.key === card.key);
        if (!now) return;
        const lines = [...now.lines];
        lines.splice(Math.min(at, lines.length), 0, line);
        edit({ ...now, lines });
      },
    });
  };

  /** An item just added to the inventory from this card. Undo takes it back out, then puts the card back as it was. */
  const offerUndoNewItem = (card: ChatDraft, item: NewItem, back: (now: ChatDraft) => ChatDraft) => setUndo({
    label: `Added “${item.name}” to the inventory`,
    restore: async () => {
      // Out of the inventory first, or the re-check would match her words to it again.
      try { await retireItem.mutateAsync({ id: item.id, data: { is_active: false } }); }
      catch (e) { toast.error(describeApiError(e)); return; }
      const now = cardsRef.current.find(c => c.key === card.key);
      if (now) edit(back(now)); else setUndo(null);
    },
  });

  /** After a save: remember where it went, then move on to the next card still to do. */
  const markSaved = (card: ChatDraft, where: Saved) => {
    setUndo(null); // a saved recipe may use the item an Undo would remove
    setSavedAs(current => ({ ...current, [card.key]: where }));
    const at = cards.indexOf(card);
    const after = [...cards.slice(at + 1), ...cards.slice(0, at)].find(isLeft);
    setCards(current => current.map(c => (c.key === card.key ? { ...c, saved: true } : c)));
    if (after) setActiveKey(after.key);
  };
  // Re-check on the way back in: the server now knows this recipe exists, so Save replaces it instead of creating a second.
  const reopen = (card: ChatDraft) => edit({ ...card, saved: false, handed_off: false });

  /** Continue on the recipe page: the lines that are settled go over as unsaved rows; the rest stay in this card. */
  const handOff = async (card: ChatDraft, lines: ChatHandOff['lines'], batch: number | null) => {
    if (!sessionId) return;
    const path = card.subject.kind === 'dish' ? `/admin/ops/recipes/dish/${card.subject.menu_item_id}` : `/admin/ops/recipes/made/${card.subject.item_id}`;
    const next = cards.map(c => (c.key === card.key ? { ...c, handed_off: true } : c));
    setCards(next);
    // Written before leaving, so coming back finds the card exactly as it was.
    if (!(await saveNow({ cards: next, activeKey, hint, saved: savedAs }, sessionId))) {
      toast.error('Could not save this recipe chat, so it was not opened in the recipe page. Try again.');
      setCards(cards);
      return;
    }
    const dropped = card.lines.length - lines.length;
    if (dropped > 0) toast.success(`${dropped} ${dropped === 1 ? 'line still needs' : 'lines still need'} your answer and stayed in the chat.`);
    navigate(path, { state: { chat: { lines, batch, back: `/admin/ops/recipes/chat?s=${sessionId}` } satisfies ChatHandOff } });
  };

  const drop = (id: string | null) => { if (id) void recipeChatApi.deleteSession(id).catch(() => undefined); };
  const resetPage = () => {
    setCards([]); setActiveKey(null); setSavedAs({}); setText(''); setError(null); setMessage(null); setThinking(false); setOpen(true); setUndo(null);
    setSaveFailed(false); setConflict(false); version.current = null; dirty.current = false; madeHere.current = null; setParams({}, { replace: true });
  };
  const removeCard = (card: ChatDraft) => {
    const name = card.subject.name ?? 'this recipe';
    const rest = cards.filter(c => c.key !== card.key);
    if (rest.length === 0) {
      // The last card takes the whole chat with it, which can't be undone: ask first.
      if (!isLeft(card)) { drop(sessionId); resetPage(); return; }
      setAsk({ title: `Remove ${name}?`, message: 'It is the only recipe in this chat, so the whole chat is deleted.', confirmText: 'Remove', onConfirm: () => { drop(sessionId); resetPage(); } });
      return;
    }
    const at = cards.indexOf(card);
    setCards(rest);
    if (activeKey === card.key) setActiveKey(rest[Math.min(at, rest.length - 1)].key);
    setUndo({
      label: `Removed ${name}`,
      restore: () => {
        setUndo(null);
        setCards(current => { const next = [...current]; next.splice(Math.min(at, next.length), 0, card); return next; });
        setActiveKey(card.key);
      },
    });
  };
  const startOver = () => {
    if (left === 0) { drop(sessionId); resetPage(); return; }
    setAsk({
      title: 'Delete this recipe chat?',
      message: `${left} ${left === 1 ? 'dish is' : 'dishes are'} still left to work on. Recipes you already saved stay saved.`,
      confirmText: 'Delete chat', onConfirm: () => { drop(sessionId); resetPage(); },
    });
  };

  const kindNow = active && active.subject.kind !== 'unknown' ? active.subject.kind : hint;
  const chooseKind = (kind: KindHint) => {
    setHint(kind);
    if (active && !active.saved) edit({ ...active, subject: { ...active.subject, kind, menu_item_id: null, item_id: null, locked: false } }, kind);
  };
  const allSaved = cards.length > 0 && !cards.some(isLeft);
  const doneCount = cards.filter(c => c.saved || c.handed_off).length;
  // The open card carries its own bar (Save, Add or fix, Undo); the floating button is only for when it doesn't.
  const hasBar = !!active && !active.saved && !active.handed_off;

  if (!loaded) return <p className="muted">Loading your recipe chat…</p>;

  return (
    <div className="rc">
      <h1>Recipe chat</h1>
      {cards.length === 0 && (
        <p className="muted">Write or paste the recipe the way you'd say it. Hindi, English and Hinglish all work. Several dishes at once are fine: each gets its own card. Your work is kept, so you can leave and come back.</p>
      )}

      {!sessionId && cards.length === 0 && <Recent onPick={id => setParams({ s: id })} onDelete={drop} />}

      {conflict && (
        <p className="err" role="alert">
          This chat was changed on another device, so this copy is no longer being saved.{' '}
          <button type="button" className="chip" onClick={() => window.location.reload()}>Load the latest</button>
        </p>
      )}
      {saveFailed && <p className="err" role="alert">Couldn't save this chat just now. Keep this page open; it will try again on your next change.</p>}

      {cards.length > 1 && (
        <>
          <span className="muted rc-count">{doneCount} of {cards.length} recipes done</span>
          <div className="rc-strip" role="tablist" aria-label="Recipes in this batch">
            {cards.map(c => {
              const b = badge(c);
              return (
                <button key={c.key} type="button" role="tab" aria-selected={c.key === activeKey} className={`rc-tab ${c.key === activeKey ? 'on' : ''}`} onClick={() => setActiveKey(c.key)}>
                  <span className="rc-tab-name">{c.subject.name ?? 'Untitled'}</span>
                  <span className={`pill ${b.tone}`}>{b.text}</span>
                </button>
              );
            })}
          </div>
        </>
      )}

      {message && <p className="rc-msg" role="status">{message}</p>}
      {allSaved && (
        <p className="rc-msg" role="status">
          Everything here is done.{' '}
          <button type="button" className="chip" onClick={() => { drop(sessionId); resetPage(); }}>Start another</button>
        </p>
      )}
      {undo && !hasBar && (
        <div className="rc-undo" role="status"><span>{undo.label}</span><button type="button" className="chip" onClick={undo.restore}>Undo</button></div>
      )}

      {active && (
        <DraftCard
          key={active.key} draft={active} busy={busy} edit={edit} patchLine={patchLine} removeLine={line => removeLine(active, line)}
          addedItem={(item, back) => offerUndoNewItem(active, item, back)}
          kind={kindNow} chooseKind={chooseKind} undo={undo} addOrFix={() => setOpen(true)}
          savedAs={savedAs[active.key] ?? null} reopen={() => reopen(active)} remove={() => removeCard(active)}
          onSaved={where => markSaved(active, where)} handOff={(lines, batch) => void handOff(active, lines, batch)}
        />
      )}

      {!active && !open && !thinking && <p className="muted">No recipe yet. Tap the button to write one.</p>}

      {thinking && <AiWorking onCancel={() => turnAbort.current?.abort()} />}

      {!open && !thinking && !hasBar && (
        <button type="button" className="rc-fab" onClick={() => setOpen(true)}>
          {active ? '＋ Add or fix something' : '✎ Write a recipe'}
        </button>
      )}

      {open && (
        <form className="rc-sheet" aria-label="Recipe input" onSubmit={e => { e.preventDefault(); void send(); }}>
          <div className="rc-sheet-head">
            <h2>{active ? 'Add or fix something' : 'Write the recipe'}</h2>
            <button type="button" className="chip" aria-label="Close" onClick={() => setOpen(false)}>✕</button>
          </div>
          {active && <span className="muted">Changes go to “{active.subject.name ?? 'the open recipe'}”. Describe another dish to start a new card.</span>}
          <textarea
            autoFocus value={text} onChange={e => setText(e.target.value)} rows={5} maxLength={2000}
            placeholder={active ? 'Add more, or fix something: “jeera 5 gram, not 10”' : EXAMPLE}
            aria-label="Recipe" enterKeyHint="enter"
          />
          {error && <span className="err" role="alert">{error}</span>}
          <div className="rc-actions">
            <button type="submit" className="btn" disabled={busy || !text.trim()}>{active ? 'Send' : 'Make a draft'}</button>
            {cards.length > 0 && <button type="button" className="btn ghost" onClick={startOver}>Delete this chat</button>}
          </div>
        </form>
      )}

      <ConfirmDialog
        isOpen={ask != null} onClose={() => setAsk(null)} onConfirm={() => { ask?.onConfirm(); setAsk(null); }}
        title={ask?.title ?? ''} message={ask?.message ?? ''} confirmText={ask?.confirmText} cancelText="Keep it" variant="danger"
      />
    </div>
  );
}

interface CardProps {
  draft: ChatDraft;
  busy: boolean;
  edit: (next: ChatDraft) => void;
  patchLine: (key: string, patch: Partial<ChatLine>) => void;
  removeLine: (line: ChatLine) => void;
  addedItem: (item: NewItem, back: (now: ChatDraft) => ChatDraft) => void;
  kind: KindHint | null;
  chooseKind: (kind: KindHint) => void;
  undo: Undo | null;
  addOrFix: () => void;
  savedAs: Saved | null;
  reopen: () => void;
  remove: () => void;
  onSaved: (done: Saved) => void;
  handOff: (lines: ChatHandOff['lines'], batch: number | null) => void;
}

const amount = (q: number | string, unit: string) => `${Number(q)} ${unit}`;

function DraftCard({ draft, busy, edit, patchLine, removeLine, addedItem, kind, chooseKind, undo, addOrFix, onSaved, savedAs, reopen, remove, handOff }: CardProps) {
  const { subject } = draft;
  const items = useInventoryItems({ is_active: true });
  /** The items in the inventory right now, not as they were when the page opened. */
  const freshItems = async () => {
    const { data, error } = await items.refetch();
    if (error || !data) throw error ?? new Error('Could not load the inventory.');
    return data.items;
  };
  const overview = useOverview();
  const createItem = useCreateItem();
  const restoreItem = useUpdateItem();
  const save = useSaveRecipe();
  const [madeUnit, setMadeUnit] = useState('g');
  const [changingKind, setChangingKind] = useState(false);

  // A recipe that already exists is replaced, keeping its overheads, target and notes: only the ingredients and yield change.
  const existingId = subject.existing_costing_id;
  const dishRecipe = useDishRecipe(subject.menu_item_id ?? 0, subject.kind === 'dish' && existingId != null);
  const madeRecipe = useMadeRecipe(subject.item_id ?? 0, subject.kind === 'made' && existingId != null);
  const existing = subject.kind === 'dish' ? dishRecipe : madeRecipe;
  const carrying = existingId != null && existing.isLoading;

  const usable = draft.lines.filter(l => l.item_id != null && !l.question && l.quantity != null && l.unit);
  const unanswered = draft.lines.length - usable.length;
  const checks = draft.lines.filter(l => l.status === 'check');
  const settledCount = draft.lines.filter(isSettled).length;
  const payload = useMemo((): DishCostingIn | null => {
    if (subject.status !== 'ok' || usable.length === 0) return null;
    if (subject.kind === 'dish' && !(draft.batch_makes && draft.batch_makes > 0)) return null;
    const base: DishCostingIn = {
      ...(subject.kind === 'dish' ? { menu_item_id: subject.menu_item_id! } : { inventory_item_id: subject.item_id! }),
      yield_units: draft.batch_makes,
      ingredients: usable.map(l => ({ inventory_item_id: l.item_id!, quantity: l.quantity!, unit: l.unit! })),
    };
    const old = existing.data;
    if (old) {
      base.target_margin_percent = old.target_margin_percent ?? null;
      base.notes = old.notes ?? null;
      for (const k of KINDS) base[k] = old[k]?.mode && old[k]?.value != null ? { mode: old[k]!.mode, value: Number(old[k]!.value) } : { mode: null, value: null };
    }
    return base;
  }, [subject, draft.batch_makes, usable, existing.data]);
  const preview = useRecipePreview(payload);
  const breakdown: CostBreakdown | undefined = payload ? preview.data : undefined;

  // Replacing a recipe: what Save would change, line by line, against the one on file.
  const diff = useMemo(() => {
    const old = existing.data;
    if (existingId == null || !old) return null;
    const names = new Map((items.data?.items ?? []).map(i => [i.id, i.name]));
    const name = (id: number) => names.get(id) ?? `Item #${id}`;
    const before = new Map(old.ingredients.map(i => [i.inventory_item_id, i]));
    const after = new Map(usable.map(l => [l.item_id!, l]));
    const added = [...after].filter(([id]) => !before.has(id)).map(([id, l]) => `${name(id)} ${amount(l.quantity!, l.unit!)}`);
    const removed = [...before].filter(([id]) => !after.has(id)).map(([id, i]) => `${name(id)} ${amount(i.quantity, i.unit)}`);
    const changed = [...after].filter(([id, l]) => { const o = before.get(id); return o && (Number(o.quantity) !== l.quantity || o.unit !== l.unit); })
      .map(([id, l]) => { const o = before.get(id)!; return `${name(id)} ${amount(o.quantity, o.unit)} → ${amount(l.quantity!, l.unit!)}`; });
    const oldBatch = old.yield_units != null ? Number(old.yield_units) : null;
    const batch = oldBatch !== draft.batch_makes ? `Batch makes ${oldBatch ?? 'auto'} → ${draft.batch_makes ?? 'auto'}` : null;
    return { added, removed, changed, batch };
  }, [existing.data, existingId, usable, items.data, draft.batch_makes]);

  const dishes = (overview.data?.rows ?? []).filter(r => r.kind === 'dish');
  const [dishQuery, setDishQuery] = useState('');

  const onSave = () => {
    if (!payload || !draft.ready) return;
    save.mutate(
      { id: existingId, data: { ...payload, history_note: 'via recipe chat' } },
      {
        onSuccess: saved => {
          toast.success('Saved');
          onSaved({ name: saved.name, path: saved.kind === 'dish' ? `/admin/ops/recipes/dish/${saved.menu_item_id}` : `/admin/ops/recipes/made/${saved.inventory_item_id}` });
        },
        onError: e => toast.error(describeApiError(e)),
      },
    );
  };

  const chooseSubject = (patch: Partial<ChatDraft['subject']>) => edit({ ...draft, subject: { ...subject, ...patch, locked: true } });
  const createMade = async () => {
    if (!subject.name) return;
    try {
      // Undo retires what Create added, and a retired name can't be added again: bring that one back.
      const name = subject.name.trim().toLowerCase();
      const { items: all } = await inventoryApi.getItems({ is_active: false });
      const retired = all.find(i => !i.is_active && i.name.trim().toLowerCase() === name);
      const unused = retired && !retired.has_recipe && Number(retired.current_quantity) === 0;
      const item = retired
        ? await restoreItem.mutateAsync({ id: retired.id, data: { is_active: true, ...(unused ? { unit: madeUnit } : {}) } })
        : await createItem.mutateAsync({ name: subject.name, unit: madeUnit, current_quantity: 0, min_threshold: 0 });
      chooseSubject({ item_id: item.id });
      addedItem(item, now => ({ ...now, subject }));
    } catch (e) { toast.error(describeApiError(e)); }
  };
  // One tap for every match the AI picked: each is listed beside the button, so nothing is accepted unseen. Questions stay open.
  const confirmAll = () => edit({ ...draft, lines: draft.lines.map(l => (l.status === 'check' ? { ...l, confirmed: true, locked: true } : l)) });

  const recipePath = subject.kind === 'dish' ? `/admin/ops/recipes/dish/${subject.menu_item_id}` : `/admin/ops/recipes/made/${subject.item_id}`;
  // Only what she has settled goes over: the recipe page shows every row as hers, so an unconfirmed pick stays here.
  const settled = draft.lines.filter(isSettled).map(l => ({ item_id: l.item_id!, quantity: l.quantity!, unit: l.unit! }));

  if (draft.handed_off) {
    return (
      <section className="rc-card">
        <header><b>{subject.name ?? 'Recipe'}</b><span className="pill ok">In recipe page</span></header>
        <p>This recipe was continued on the recipe page. Save it there.</p>
        <div className="rc-actions">
          <Link className="btn" to={recipePath}>Open the recipe page</Link>
          <button type="button" className="btn ghost" onClick={reopen}>Bring it back here</button>
        </div>
      </section>
    );
  }

  if (draft.saved) {
    return (
      <section className="rc-card">
        <header><b>{subject.name ?? 'Recipe'}</b><span className="pill ok">Saved ✓</span></header>
        <p>{draft.lines.length} ingredients saved.</p>
        <div className="rc-actions">
          {savedAs && <Link className="btn" to={savedAs.path}>Open the recipe</Link>}
          <button type="button" className="btn ghost" onClick={reopen}>Edit again</button>
        </div>
      </section>
    );
  }

  const kindSettled = subject.status === 'ok' && !changingKind;
  const floor = breakdown && (!breakdown.is_complete || unanswered > 0) ? '≥ ' : '';
  const progress = draft.ready
    ? `All ${draft.lines.length} lines ready`
    : [
      `${settledCount} of ${draft.lines.length} lines ready`,
      checks.length > 0 && `${checks.length} to confirm`,
      draft.questions.length > 0 && `${draft.questions.length} to answer`,
    ].filter(Boolean).join(' · ');

  return (
    <section className="rc-card rc-has-bar" aria-live="polite">
      <div className="rc-main">
        <header>
          <b>{subject.name ?? 'Untitled recipe'}</b>
          {kindSettled && (
            <button type="button" className="chip" onClick={() => setChangingKind(true)} aria-label={`${kind === 'dish' ? 'A dish we sell' : 'Something we make'}. Change`}>
              {kind === 'dish' ? 'Dish' : 'Made item'} · change
            </button>
          )}
          <button type="button" className="chip rc-remove" onClick={remove}>Remove</button>
        </header>

        {!kindSettled && (
          <div className="rc-kind">
            <div className="seg" role="group" aria-label={`What is ${subject.name ?? 'this recipe'} for`}>
              <button type="button" aria-pressed={kind === 'dish'} onClick={() => { setChangingKind(false); if (kind !== 'dish') chooseKind('dish'); }}>A dish we sell</button>
              <button type="button" aria-pressed={kind === 'made'} onClick={() => { setChangingKind(false); if (kind !== 'made') chooseKind('made'); }}>Something we make</button>
            </div>
            {changingKind && <span className="muted">Switching looks “{subject.name}” up again as {kind === 'dish' ? 'something we make' : 'a menu dish'}.</span>}
          </div>
        )}

        {subject.status === 'ask' && (
          <div className="rc-q">
            <p>{subject.question}</p>
            {subject.candidates.map(c => (
              <button key={c.id} type="button" className="chip" onClick={() => chooseSubject(subject.kind === 'dish' ? { menu_item_id: c.id } : { item_id: c.id })}>{c.name}</button>
            ))}
            {subject.kind === 'dish' && (
              <>
                <input type="search" placeholder="Search the menu" aria-label="Search the menu" value={dishQuery} onChange={e => setDishQuery(e.target.value)} />
                {dishQuery.trim() && dishes.filter(d => d.name.toLowerCase().includes(dishQuery.trim().toLowerCase())).slice(0, 6).map(d => (
                  <button key={d.menu_item_id} type="button" className="chip" onClick={() => chooseSubject({ menu_item_id: d.menu_item_id, name: d.name })}>{d.name}</button>
                ))}
              </>
            )}
            {subject.kind === 'made' && subject.can_create && (
              <p>
                <select aria-label="Unit" value={madeUnit} onChange={e => setMadeUnit(e.target.value)}>{UNITS.map(u => <option key={u}>{u}</option>)}</select>{' '}
                <button type="button" className="btn ghost" disabled={createItem.isPending || restoreItem.isPending} onClick={() => void createMade()}>Create “{subject.name}”</button>
              </p>
            )}
          </div>
        )}

        {existingId != null && subject.status === 'ok' && !diff && (
          <p className="warn">This {subject.kind === 'dish' ? 'dish' : 'item'} already has a recipe. Saving replaces its ingredients; its charges and notes stay.</p>
        )}
        {diff && subject.status === 'ok' && (
          <details className="rc-diff" open={diff.removed.length > 0}>
            <summary className="warn">
              Replaces the recipe on file:{' '}
              {[diff.added.length > 0 && `${diff.added.length} new`, diff.changed.length > 0 && `${diff.changed.length} changed`, diff.removed.length > 0 && `${diff.removed.length} removed`, diff.batch && 'batch changed']
                .filter(Boolean).join(' · ') || 'no ingredient changes'}
            </summary>
            <ul>
              {diff.removed.map(t => <li key={`r${t}`}><span className="pill bad">removed</span> {t}</li>)}
              {diff.changed.map(t => <li key={`c${t}`}><span className="pill warn">changed</span> {t}</li>)}
              {diff.added.map(t => <li key={`a${t}`}><span className="pill ok">new</span> {t}</li>)}
              {diff.batch && <li><span className="pill warn">changed</span> {diff.batch}</li>}
            </ul>
            <span className="muted">Compared with the lines that would be saved now. Its charges and notes stay.</span>
          </details>
        )}

        <label className="rc-batch">
          {subject.kind === 'made' ? 'Batch makes (optional, in the item’s unit)' : 'Batch makes (portions)'}
          <input
            inputMode="decimal" key={draft.batch_makes ?? 'none'} defaultValue={draft.batch_makes ?? ''}
            onBlur={e => { const n = Number(e.target.value.replace(',', '.')); const v = e.target.value.trim() && Number.isFinite(n) && n > 0 ? n : null; if (v !== draft.batch_makes) edit({ ...draft, batch_makes: v, batch_locked: true }); }}
          />
          {draft.batch_question && <span className="warn">{draft.batch_question}</span>}
        </label>

        {checks.length >= 2 && (
          <div className="rc-confirm">
            <span>The AI picked {checks.length} items. Are these right?</span>
            <ul>{checks.map(l => <li key={l.key}>“{l.name_as_said || l.heard}” → <b>{l.item_name}</b></li>)}</ul>
            <button type="button" className="btn ghost" disabled={busy} onClick={confirmAll}>Yes, all {checks.length} are right</button>
          </div>
        )}

        <ul className="rc-lines">
          {draft.lines.map(line => (
            <LineRow key={line.key} line={line} items={items.data?.items ?? []} freshItems={freshItems} patch={patch => patchLine(line.key, patch)} remove={() => removeLine(line)}
              added={item => addedItem(item, now => ({ ...now, lines: now.lines.map(l => (l.key === line.key ? line : l)) }))} />
          ))}
          {draft.lines.length === 0 && <li className="muted">No ingredients yet.</li>}
        </ul>

        {draft.ignored.length > 0 && <p className="muted">Left out (set on the recipe page): {draft.ignored.join(', ')}</p>}

        {breakdown && payload && (
          <div className="rc-sum">
            <span>Raw material {rupees(breakdown.raw_material_cost)} ÷ {Number(breakdown.yield_units)} = <b>{floor}{rupees(breakdown.raw_cost_per_unit)}</b> each</span>
            {unanswered > 0 && <span className="muted">So far: {unanswered} {unanswered === 1 ? 'line is' : 'lines are'} not counted until answered.</span>}
            {checks.length > 0 && <span className="muted">Counts {checks.length} {checks.length === 1 ? 'item' : 'items'} you haven’t confirmed yet.</span>}
            {unanswered === 0 && subject.kind === 'dish' && breakdown.selling_price != null && breakdown.margin_percent != null && (
              <span>Menu price {rupees(breakdown.selling_price)} · margin {Math.round(Number(breakdown.margin_percent))}% with the usual charges</span>
            )}
            {!breakdown.is_complete && <span className="muted">Some prices are missing, so the cost is a floor.</span>}
          </div>
        )}

        {subject.status === 'ok' && (
          <div className="rc-actions">
            <button type="button" className="btn ghost" disabled={busy} onClick={() => handOff(settled, draft.batch_makes)}>Open in recipe page</button>
          </div>
        )}
      </div>

      <div className="rc-bar">
        {undo && (
          <div className="rc-undo" role="status"><span>{undo.label}</span><button type="button" className="chip" onClick={undo.restore}>Undo</button></div>
        )}
        <div className="rc-bar-sum">
          <span className={draft.ready ? '' : 'muted'}>{progress}</span>
          {breakdown && payload && <b className="num">{floor}{rupees(breakdown.raw_cost_per_unit)} each</b>}
        </div>
        <div className="rc-bar-acts">
          <button type="button" className="btn ghost" onClick={addOrFix}><PencilSimple size={18} aria-hidden="true" /> Add or fix</button>
          <button type="button" className="btn" disabled={!draft.ready || busy || save.isPending || carrying || !payload} onClick={onSave}>
            {existingId != null ? 'Replace recipe' : 'Save recipe'}
          </button>
        </div>
      </div>
    </section>
  );
}

/** The unit a new item starts in, from how she measured it. The setup grid is where it gets finalised. */
function startUnit(unit: string | null): string {
  const u = (unit ?? '').toLowerCase();
  if (/^(ml|l|ltr|(milli)?lit(re|er)s?)$/.test(u)) return 'ml';
  if (/^(pcs?|pieces?)$/.test(u)) return 'pcs';
  return 'g';
}

function LineRow({ line, items, freshItems, patch, remove, added }: {
  line: ChatLine;
  items: { id: number; name: string; brand?: string | null; unit: string }[];
  freshItems: () => Promise<{ id: number }[]>;
  patch: (p: Partial<ChatLine>) => void;
  remove: () => void;
  added: (item: NewItem) => void;
}) {
  const [query, setQuery] = useState('');
  const [adding, setAdding] = useState(false);
  // The name for a new inventory item while she is checking it; null when that form is closed.
  const [newName, setNewName] = useState<string | null>(null);
  // On a Check row: she said "not this one", so show the similar items, the search and add-new too.
  const [changing, setChanging] = useState(false);
  const setBrand = useSetBrand();
  const matches = query.trim() ? items.filter(i => i.name.toLowerCase().includes(query.trim().toLowerCase())).slice(0, 6) : [];
  const pick = (id: number) => { setQuery(''); setChanging(false); setNewName(null); patch({ item_id: id, confirmed: true, locked: true, alternatives: [] }); };
  const addNew = async () => {
    const name = newName?.trim();
    if (!name || adding) return;
    setAdding(true);
    try {
      const before = await freshItems();
      // "Amul fresh cream" becomes the item "fresh cream" with brand Amul; the unit follows what she measured it in.
      const item = await inventoryApi.quickAddItem(name, startUnit(line.unit));
      // The server hands back an item already called this. That one isn't ours to brand, or to take out with Undo.
      const isNew = !before.some(i => i.id === item.id);
      const brand = line.brand_as_said?.trim();
      if (isNew && brand) await setBrand.mutateAsync({ id: item.id, brand }).catch(e => toast.error(`Added, but without the brand: ${describeApiError(e)}`));
      pick(item.id);
      if (isNew) added(item); else toast.success(`${item.name} was already in the inventory, so that one is used.`);
    }
    catch (e) { toast.error(describeApiError(e)); }
    finally { setAdding(false); }
  };
  const units = line.item_unit && !UNITS.includes(line.item_unit) ? [...UNITS, line.item_unit] : UNITS;
  const label = line.status === 'check' ? <span className="pill warn">check</span> : line.status === 'ask' ? <span className="pill warn">needs you</span> : null;

  return (
    <li className={`rc-line ${line.status}${line.question ? ' open' : ''}`}>
      <div className="rc-heard" title="What you wrote">“{line.heard}” {label}</div>
      <div className="rc-item">
        <b>{line.item_name ?? '?'}</b>
        {line.not_costed && <span className="muted">yes/no item, not costed</span>}
        {line.item_id != null && !line.not_costed && (
          <span className="rc-amount">
            <input
              inputMode="decimal" aria-label={`Amount of ${line.item_name}`} key={`${line.key}:${line.quantity ?? ''}`} defaultValue={line.quantity ?? ''}
              onBlur={e => { const n = Number(e.target.value.replace(',', '.')); const v = e.target.value.trim() && Number.isFinite(n) && n > 0 ? n : null; if (v !== line.quantity) patch({ quantity: v, locked: true }); }}
            />
            <select aria-label={`Unit for ${line.item_name}`} value={units.includes(line.unit ?? '') ? line.unit! : ''} onChange={e => patch({ unit: e.target.value, locked: true })}>
              {!units.includes(line.unit ?? '') && <option value="">{line.unit ?? 'unit'}</option>}
              {units.map(u => <option key={u}>{u}</option>)}
            </select>
          </span>
        )}
      </div>
      {line.status === 'check' && !changing && (
        <div className="rc-q">
          <button type="button" className="chip" onClick={() => patch({ confirmed: true, locked: true })}>Yes, {line.item_name}</button>
          <button type="button" className="chip" onClick={() => setChanging(true)}>Change</button>
        </div>
      )}
      {line.item_id != null && !line.not_costed && line.question && <p className="warn">{line.question}</p>}
      {line.note && <p className="warn">{line.note}</p>}

      {(line.status === 'ask' || changing) && (
        <div className="rc-q">
          <p>{line.question ?? `Pick the right item for “${line.name_as_said || line.heard}”, or make a new one.`}</p>
          {line.candidates.length > 0 && <span className="muted">Existing items that look similar:</span>}
          {line.candidates.map(c => <button key={c.id} type="button" className="chip" onClick={() => pick(c.id)}>{c.name}{c.brand ? ` · ${c.brand}` : ''}</button>)}
          <input type="search" placeholder="Search inventory" aria-label="Search inventory" value={query} onChange={e => setQuery(e.target.value)} />
          {matches.map(i => <button key={i.id} type="button" className="chip" onClick={() => pick(i.id)}>{i.name}{i.brand ? ` · ${i.brand}` : ''}</button>)}
          {newName == null && (
            <button type="button" className="chip rc-new-open" onClick={() => setNewName((line.name_as_said || line.heard).trim())}><Plus size={14} aria-hidden="true" /> Not in the inventory? Add it</button>
          )}
          {newName != null && (
            <form className="rc-new" onSubmit={e => { e.preventDefault(); void addNew(); }}>
              <label>
                Name in the inventory
                <input autoFocus value={newName} maxLength={200} onChange={e => setNewName(e.target.value)} onFocus={e => e.target.select()} />
              </label>
              <span className="muted">Use the name on your stock list, like “Milk” for doodh.{line.brand_as_said ? ` Brand: ${line.brand_as_said}.` : ''} Counted in {startUnit(line.unit)}.</span>
              <div className="rc-actions">
                <button type="submit" className="btn ghost" disabled={adding || !newName.trim()}>{adding ? 'Adding…' : 'Add to inventory'}</button>
                <button type="button" className="chip" onClick={() => setNewName(null)}>Cancel</button>
              </div>
            </form>
          )}
          {changing && <button type="button" className="chip" onClick={() => setChanging(false)}>Keep {line.item_name}</button>}
        </div>
      )}
      <button type="button" className="rc-x" aria-label={`Remove ${line.heard}`} onClick={remove}><X size={18} /></button>
    </li>
  );
}
