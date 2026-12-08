import { NavLink, Outlet } from 'react-router-dom';
import { useAuth } from '../hooks/useAuth';
import { useTheme } from '../contexts/ThemeContext';
import { pickBranch } from '../api/client';
import './ops.css';

/** The ops pages' own chrome: a thin top bar, no POS sidebar. */
export default function OpsLayout() {
  const { isOwner, branch } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const link = ({ isActive }: { isActive: boolean }) => (isActive ? 'active' : undefined);
  const marys = branch === 'mk';
  return (
    <div className="ops">
      <nav className="ops-bar" aria-label="Ops">
        {isOwner ? (
          <div className="seg ops-branch" role="group" aria-label="Branch">
            <button type="button" aria-pressed={!marys} onClick={() => pickBranch('lily')}>Lily Cafe</button>
            <button type="button" aria-pressed={marys} onClick={() => pickBranch('mk')}>Mary's Kitchen</button>
          </div>
        ) : marys && <span className="ops-branch-name">Mary's Kitchen</span>}
        <div className="ops-links">
          <NavLink to="/admin/ops/inventory" className={link}>Inventory</NavLink>
          <NavLink to="/admin/ops/count" className={link}>Count</NavLink>
          <NavLink to="/admin/ops/sheet" className={link}>Daily sheet</NavLink>
          {marys && <NavLink to="/admin/ops/sales" className={link}>Sales</NavLink>}
          <NavLink to="/admin/ops/transfers" className={link}>Transfers</NavLink>
          <NavLink to="/admin/ops/order" className={link}>Order</NavLink>
          <NavLink to="/admin/ops/log" className={link}>Stock log</NavLink>
          {isOwner && <NavLink to="/admin/ops/setup" className={link}>Setup</NavLink>}
          {isOwner && <NavLink to="/admin/ops/recipes" className={link}>Recipes</NavLink>}
          <NavLink to="/admin/ops/attendance" className={link}>Attendance</NavLink>
          {isOwner && <NavLink to="/admin/ops/staff" className={link}>Staff</NavLink>}
          {isOwner && <NavLink to="/admin/ops/pay" className={link}>Pay</NavLink>}
          <NavLink to="/admin/ops/waste" className={link}>Waste log</NavLink>
          {isOwner && <NavLink to="/admin/ops/vendors" className={link}>Vendors</NavLink>}
        </div>
        <button type="button" onClick={toggleTheme}>
          <span className="long">{theme === 'dark' ? 'Light mode' : 'Dark mode'}</span>
          <span className="short">{theme === 'dark' ? 'Light' : 'Dark'}</span>
        </button>
        <NavLink to={marys && !isOwner ? '/admin/cash-counter' : '/admin/active-orders'}>
          <span className="long">Back to admin</span>
          <span className="short">Admin</span>
        </NavLink>
      </nav>
      <main className="ops-main">
        <Outlet />
      </main>
    </div>
  );
}
