import {
  Basket, BookOpen, ClipboardText, ClockCounterClockwise, CurrencyInr, GearSix, ListChecks,
  Notebook, Package, Receipt, UserCheck, UsersThree, type Icon,
} from '@phosphor-icons/react';
import type { NavIcon } from '../../utils/adminNav';

const ICONS: Record<NavIcon, Icon> = {
  orders: ClipboardText, sales: Receipt, cash: CurrencyInr, attendance: UserCheck, run: Basket,
  sheet: Notebook, count: ListChecks, stock: Package, history: ClockCounterClockwise,
  staff: UsersThree, recipes: BookOpen, setup: GearSix,
};

export default function AdminNavIcon({ name, size = 22 }: { name: NavIcon; size?: number }) {
  const Glyph = ICONS[name];
  return <Glyph size={size} weight="duotone" aria-hidden="true" className="shrink-0" />;
}
