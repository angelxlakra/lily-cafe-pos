// The one list of admin pages. The sidebar, the phone menu and the phone bar all read it.

export type NavIcon =
  | 'orders' | 'sales' | 'cash' | 'attendance' | 'run' | 'sheet' | 'count'
  | 'stock' | 'history' | 'staff' | 'recipes' | 'setup';

export interface NavPage {
  to: string;
  label: string;
  /** Shorter label for the phone bar. Having one puts the page in the bar. */
  bar?: string;
  icon?: NavIcon;
  ownerOnly?: boolean;
  /** Shown in this branch only; both when unset. */
  branch?: 'lily' | 'mk';
}

export interface NavGroup {
  id: string;
  label: string;
  icon?: NavIcon;
  pages: NavPage[];
}

export const DAILY = 'daily';

const GROUPS: NavGroup[] = [
  {
    id: DAILY, label: 'Every day', pages: [
      { to: '/admin/order-history', label: 'Order history', icon: 'history', branch: 'lily' },
      { to: '/admin/active-orders', label: 'Active orders', bar: 'Orders', icon: 'orders', branch: 'lily' },
      { to: '/admin/ops/sales', label: 'Daily sales', bar: 'Sales', icon: 'sales', branch: 'mk' },
      { to: '/admin/cash-counter', label: 'Cash counter', bar: 'Cash', icon: 'cash' },
      { to: '/admin/ops/attendance', label: 'Attendance', bar: 'Attendance', icon: 'attendance' },
      { to: '/admin/ops/run', label: 'Morning run', icon: 'run' },
      { to: '/admin/ops/sheet', label: 'Daily sheet', icon: 'sheet' },
      { to: '/admin/ops/count', label: 'Inventory count', bar: 'Count', icon: 'count' },
    ],
  },
  {
    id: 'stock', label: 'Stock', icon: 'stock', pages: [
      { to: '/admin/ops/inventory', label: 'Inventory' },
      { to: '/admin/ops/order', label: 'Vendor orders', ownerOnly: true, branch: 'lily' }, // Mary's buys nothing itself
      { to: '/admin/ops/transfers', label: 'Transfers' },
      { to: '/admin/ops/log', label: 'Stock log' },
      { to: '/admin/ops/waste', label: 'Waste log' },
    ],
  },
  {
    id: 'tables', label: 'Tables', icon: 'orders', pages: [ // one page: the sidebar shows it as a plain link
      { to: '/tables', label: 'Tables', branch: 'lily' },
    ],
  },
  {
    id: 'staff', label: 'Staff management', icon: 'staff', pages: [
      { to: '/admin/ops/staff', label: 'Staff list', ownerOnly: true },
      { to: '/admin/ops/pay', label: 'Pay', ownerOnly: true },
    ],
  },
  {
    id: 'menu', label: 'Menu and recipes', icon: 'recipes', pages: [
      { to: '/admin/menu', label: 'Menu', branch: 'lily' },
      { to: '/admin/ops/recipes', label: 'Recipes', ownerOnly: true },
    ],
  },
  {
    id: 'setup', label: 'Reports and setup', icon: 'setup', pages: [
      { to: '/admin/analytics', label: 'Analytics', ownerOnly: true, branch: 'lily' },
      { to: '/admin/ops/vendors', label: 'Vendors', ownerOnly: true, branch: 'lily' },
      { to: '/admin/ops/setup', label: 'Items and categories', ownerOnly: true },
      { to: '/admin/settings', label: 'Cafe settings', ownerOnly: true, branch: 'lily' },
    ],
  },
];

/** The groups and pages this login can use in this branch; empty groups are left out. */
export function navFor(isOwner: boolean, branch: 'lily' | 'mk'): NavGroup[] {
  return GROUPS
    .map(g => ({ ...g, pages: g.pages.filter(p => (isOwner || !p.ownerOnly) && (!p.branch || p.branch === branch)) }))
    .filter(g => g.pages.length > 0);
}

/** A page inside another lights up its parent: one recipe is still Recipes. */
export const isOnPage = (pathname: string, to: string): boolean =>
  pathname === to || pathname.startsWith(`${to}/`);

export const activeGroupId = (groups: NavGroup[], pathname: string): string | null =>
  groups.find(g => g.pages.some(p => isOnPage(pathname, p.to)))?.id ?? null;
