import { useEffect, useMemo, useRef, useState } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import { CaretDown, ClipboardText, List, Notebook, Package, SquaresFour, X } from '@phosphor-icons/react';
import { useAuth } from '../hooks/useAuth';
import { useTheme } from '../contexts/ThemeContext';
import { pickBranch } from '../api/client';
import './ops.css';

interface NavItem {
  to: string;
  label: string;
}

interface NavGroup {
  id: string;
  label: string;
  items: NavItem[];
}

function isPathActive(pathname: string, to: string): boolean {
  return pathname === to || pathname.startsWith(`${to}/`);
}

/** The ops pages' own chrome: a thin top bar on desktop, and a grouped collapsible menu on phones. */
export default function OpsLayout() {
  const { isOwner, branch } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const { pathname } = useLocation();
  const linksRef = useRef<HTMLDivElement>(null);
  const marys = branch === 'mk';
  const link = ({ isActive }: { isActive: boolean }) => (isActive ? 'active' : undefined);

  const groups = useMemo<NavGroup[]>(() => {
    const daily: NavItem[] = [
      { to: '/admin/ops/inventory', label: 'Inventory' },
      { to: '/admin/ops/run', label: 'Morning run' },
      { to: '/admin/ops/count', label: 'Count' },
      { to: '/admin/ops/sheet', label: 'Daily sheet' },
      ...(marys ? [{ to: '/admin/ops/sales', label: 'Sales' }] : []),
      { to: '/admin/ops/waste', label: 'Waste log' },
    ];
    const supply: NavItem[] = [
      { to: '/admin/ops/order', label: 'Order' },
      { to: '/admin/ops/transfers', label: 'Transfers' },
      { to: '/admin/ops/log', label: 'Stock log' },
      ...(isOwner ? [{ to: '/admin/ops/vendors', label: 'Vendors' }] : []),
    ];
    const staff: NavItem[] = [
      { to: '/admin/ops/attendance', label: 'Attendance' },
      ...(isOwner ? [{ to: '/admin/ops/staff', label: 'Staff' }, { to: '/admin/ops/pay', label: 'Pay' }] : []),
    ];
    const setup: NavItem[] = isOwner
      ? [{ to: '/admin/ops/setup', label: 'Setup' }, { to: '/admin/ops/recipes', label: 'Recipes' }]
      : [];
    return [
      { id: 'daily', label: 'Daily', items: daily },
      { id: 'supply', label: 'Supply', items: supply },
      { id: 'staff', label: 'Staff', items: staff },
      ...(setup.length > 0 ? [{ id: 'setup', label: 'Setup', items: setup }] : []),
    ];
  }, [isOwner, marys]);

  const activeGroupId = useMemo(
    () => groups.find(g => g.items.some(i => isPathActive(pathname, i.to)))?.id ?? 'daily',
    [groups, pathname],
  );
  const currentLabel = useMemo(
    () => groups.flatMap(g => g.items).find(i => isPathActive(pathname, i.to))?.label ?? 'Ops',
    [groups, pathname],
  );

  const [menuOpen, setMenuOpen] = useState(false);
  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>({});

  // Close the mobile menu on navigation and keep the active group ready.
  useEffect(() => {
    setMenuOpen(false);
  }, [pathname]);

  // Close the mobile menu on Escape.
  useEffect(() => {
    if (!menuOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setMenuOpen(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [menuOpen]);

  const toggleMenu = () => {
    setMenuOpen(wasOpen => {
      if (!wasOpen) {
        // Expand only the active section by default so all groups stay visible without scrolling.
        setOpenGroups({ [activeGroupId]: true });
      }
      return !wasOpen;
    });
  };

  const toggleGroup = (id: string) => {
    // Single-open accordion keeps all group headers visible without vertical scroll on small phones.
    setOpenGroups(prev => (prev[id] ? {} : { [id]: true }));
  };

  const desktopLinks = (
    <div className="ops-links" ref={linksRef}>
      {groups.flatMap(g => g.items).map(item => (
        <NavLink key={item.to} to={item.to} className={link}>{item.label}</NavLink>
      ))}
    </div>
  );

  const isMoreActive = menuOpen || !(
    isPathActive(pathname, '/admin/ops/inventory')
    || isPathActive(pathname, '/admin/ops/count')
    || isPathActive(pathname, '/admin/ops/sheet')
  );

  return (
    <div className="ops" data-branch={marys ? 'mk' : 'lily'}>
      <nav className="ops-bar" aria-label="Ops">
        <button
          type="button"
          className="ops-menu-trigger"
          aria-expanded={menuOpen}
          aria-controls="ops-mobile-menu"
          onClick={toggleMenu}
        >
          {menuOpen ? <X size={20} weight="bold" aria-hidden="true" /> : <List size={20} weight="bold" aria-hidden="true" />}
          <span className="ops-menu-cur">{currentLabel}</span>
          <span className="ops-menu-branch">{marys ? "Mary's" : 'Lily'}</span>
          <CaretDown size={15} weight="bold" aria-hidden="true" className={menuOpen ? 'open' : undefined} />
        </button>

        {isOwner ? (
          <div className="seg ops-branch" role="group" aria-label="Branch">
            <button type="button" aria-pressed={!marys} onClick={() => pickBranch('lily')}>Lily Cafe</button>
            <button type="button" aria-pressed={marys} onClick={() => pickBranch('mk')}>Mary's Kitchen</button>
          </div>
        ) : marys && <span className="ops-branch-name">Mary's Kitchen</span>}

        {desktopLinks}

        <button type="button" onClick={toggleTheme}>
          <span className="long">{theme === 'dark' ? 'Light mode' : 'Dark mode'}</span>
          <span className="short">{theme === 'dark' ? 'Light' : 'Dark'}</span>
        </button>
        <NavLink to={marys && !isOwner ? '/admin/cash-counter' : '/admin/active-orders'}>
          <span className="long">Back to admin</span>
          <span className="short">Admin</span>
        </NavLink>
      </nav>

      {menuOpen && (
        <div className="ops-drawer-wrap">
          <div className="ops-drawer-scrim" onClick={() => setMenuOpen(false)} aria-hidden="true" />
          <div id="ops-mobile-menu" className="ops-drawer" role="region" aria-label="Ops navigation">
            {isOwner ? (
              <div className="seg ops-drawer-branch" role="group" aria-label="Branch">
                <button type="button" aria-pressed={!marys} onClick={() => pickBranch('lily')}>Lily Cafe</button>
                <button type="button" aria-pressed={marys} onClick={() => pickBranch('mk')}>Mary's Kitchen</button>
              </div>
            ) : marys && <p className="ops-drawer-branch-name">Mary's Kitchen</p>}

            <div className="ops-drawer-groups">
              {groups.map(group => {
                if (group.items.length === 1) {
                  const only = group.items[0];
                  return (
                    <NavLink
                      key={group.id}
                      to={only.to}
                      className={({ isActive }) => `ops-drawer-solo${isActive ? ' active' : ''}`}
                      onClick={() => setMenuOpen(false)}
                    >
                      {only.label}
                    </NavLink>
                  );
                }
                const isOpen = !!openGroups[group.id];
                const hasActive = group.items.some(i => isPathActive(pathname, i.to));
                return (
                  <div key={group.id} className="ops-drawer-group">
                    <button
                      type="button"
                      className={`ops-drawer-head${hasActive ? ' has-active' : ''}`}
                      aria-expanded={isOpen}
                      aria-controls={`ops-group-${group.id}`}
                      onClick={() => toggleGroup(group.id)}
                    >
                      <span className="ops-drawer-label">
                        {group.label}
                        {hasActive && !isOpen && <span className="ops-drawer-dot" aria-hidden="true" />}
                      </span>
                      <span className="ops-drawer-meta">
                        <span className="ops-drawer-count">{group.items.length}</span>
                        <CaretDown size={16} weight="bold" aria-hidden="true" className={isOpen ? 'open' : undefined} />
                      </span>
                    </button>
                    {isOpen && (
                      <div id={`ops-group-${group.id}`} className="ops-drawer-items">
                        {group.items.map(item => (
                          <NavLink
                            key={item.to}
                            to={item.to}
                            className={link}
                            onClick={() => setMenuOpen(false)}
                          >
                            {item.label}
                          </NavLink>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}

      <main className="ops-main">
        <Outlet />
      </main>

      <nav className="ops-bnav" aria-label="Quick ops navigation">
        <NavLink to="/admin/ops/inventory" className={link} onClick={() => setMenuOpen(false)}>
          <Package size={20} weight="regular" aria-hidden="true" />
          <span>Inventory</span>
        </NavLink>
        <NavLink to="/admin/ops/count" className={link} onClick={() => setMenuOpen(false)}>
          <ClipboardText size={20} weight="regular" aria-hidden="true" />
          <span>Count</span>
        </NavLink>
        <NavLink to="/admin/ops/sheet" className={link} onClick={() => setMenuOpen(false)}>
          <Notebook size={20} weight="regular" aria-hidden="true" />
          <span>Sheet</span>
        </NavLink>
        <button
          type="button"
          className={isMoreActive ? 'active' : undefined}
          aria-expanded={menuOpen}
          aria-controls="ops-mobile-menu"
          onClick={toggleMenu}
        >
          <SquaresFour size={20} weight="regular" aria-hidden="true" />
          <span>More</span>
        </button>
      </nav>
    </div>
  );
}
