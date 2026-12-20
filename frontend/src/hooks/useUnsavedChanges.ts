import { useEffect, useState } from 'react';

const unsaved = new Map<symbol, string | undefined>();

/** True when it's fine to go: nothing is unsaved, or the person chose to leave anyway. */
export const okToLeave = () =>
  unsaved.size === 0 || window.confirm([...unsaved.values()].find(Boolean) ?? 'Leave without saving? What you entered here will be lost.');

/** Before a reload the person already agreed to, so the browser doesn't ask a second time. */
export const forgetUnsaved = () => unsaved.clear();

/** While `dirty`, leaving by the menu, a link, a reload or closing the tab asks first. */
// ponytail: Back and navigate() in code aren't caught; that needs React Router's data router (useBlocker).
export function useUnsavedChanges(dirty: boolean, message?: string) {
  useEffect(() => {
    if (!dirty) return;
    const token = Symbol();
    const warn = (event: BeforeUnloadEvent) => { if (unsaved.size) event.preventDefault(); };
    unsaved.set(token, message);
    window.addEventListener('beforeunload', warn);
    return () => {
      unsaved.delete(token);
      window.removeEventListener('beforeunload', warn);
    };
  }, [dirty, message]);
}

/** The same for a form that starts filled in: dirty once `value` differs from what it was first. Call the result after a save that keeps the form open. */
export function useWarnIfEdited(value: unknown) {
  const now = JSON.stringify(value);
  const [start, setStart] = useState(now);
  useUnsavedChanges(now !== start);
  return () => setStart(now);
}

/** Catches every link to another page before React Router sees the click. Mounted once, in AdminLayout. */
export function useLeaveGuard() {
  useEffect(() => {
    const onClick = (event: MouseEvent) => {
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const link = (event.target as Element).closest?.<HTMLAnchorElement>('a[href]');
      if (!link || link.target === '_blank' || link.origin !== location.origin || link.pathname === location.pathname) return;
      if (okToLeave()) return;
      event.preventDefault();
      event.stopPropagation();
    };
    document.addEventListener('click', onClick, true);
    return () => document.removeEventListener('click', onClick, true);
  }, []);
}
