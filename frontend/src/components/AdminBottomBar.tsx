import { NavLink, useLocation } from 'react-router-dom';
import { DotsThreeOutline } from '@phosphor-icons/react';
import { useSidebar } from '../context/SidebarContext';
import { currentBranch } from '../api/client';
import { isOnPage, type NavGroup } from '../utils/adminNav';
import AdminNavIcon from './icons/AdminNavIcon';

const tab = (active: boolean) => `
  flex-auto min-w-0 h-16 flex flex-col items-center justify-center gap-1 text-xs font-semibold
  ${active ? 'bg-[#6F4E37] text-[#F5E6D3]' : 'text-neutral-text-light active:bg-cream/60'}
`;

/** Phones and tablets: the daily jobs one tap away on every admin page, the rest behind More. */
export default function AdminBottomBar({ groups, isOwner }: { groups: NavGroup[]; isOwner: boolean }) {
  const { isMobileOpen, setMobileOpen } = useSidebar();
  const { pathname } = useLocation();
  const tabs = groups.flatMap(g => g.pages).filter(p => p.bar);
  const elsewhere = !tabs.some(p => isOnPage(pathname, p.to));
  return (
    <nav
      data-behind-menu
      aria-label="Daily jobs"
      className="lg:hidden fixed inset-x-0 bottom-0 z-40 flex bg-off-white border-t border-neutral-border pb-[env(safe-area-inset-bottom)]"
    >
      {tabs.map(p => (
        <NavLink key={p.to} to={p.to} className={({ isActive }) => tab(isActive)}>
          <AdminNavIcon name={p.icon!} />
          {p.bar}
        </NavLink>
      ))}
      <button id="admin-more" type="button" aria-expanded={isMobileOpen} aria-controls="admin-menu" onClick={() => setMobileOpen(true)} className={tab(elsewhere || isMobileOpen)}>
        {/* The owner works in two branches: the switch is in this menu, so its button says which one is on. */}
        {isOwner ? (
          <span className="rounded-md border border-current px-1.5 leading-5">{currentBranch() === 'mk' ? "Mary's" : 'Lily'}</span>
        ) : (
          <DotsThreeOutline size={22} weight="duotone" aria-hidden="true" />
        )}
        More
      </button>
    </nav>
  );
}
