import { Outlet } from "react-router-dom";
import AdminBottomBar from "./AdminBottomBar";
import Sidebar from "./Sidebar";
import { useSidebar } from "../context/SidebarContext";
import { currentBranch, tokenClaims } from "../api/client";
import { useLeaveGuard } from "../hooks/useUnsavedChanges";
import { navFor } from "../utils/adminNav";

/**
 * Every admin page's frame: the sidebar from lg up, the bottom bar below it.
 * The root is `relative` so a hidden label deep in a wide table can't widen the page and push the bar off screen.
 * --admin-side and --admin-bar say how much room they take, for anything a page pins to the screen.
 */
export default function AdminLayout() {
  useLeaveGuard();
  const { isCollapsed } = useSidebar();
  // The token knows the role at once, so owner pages don't pop in after /auth/verify.
  const isOwner = tokenClaims().role === "owner";
  const groups = navFor(isOwner, currentBranch());

  return (
    <div
      className={`
        relative flex min-h-screen overflow-x-hidden bg-neutral-background
        [--admin-side:0px] [--admin-bar:calc(4rem+env(safe-area-inset-bottom,0px))] lg:[--admin-bar:0px]
        ${isCollapsed ? "lg:[--admin-side:5rem]" : "lg:[--admin-side:15rem]"}
      `}
    >
      <Sidebar groups={groups} isOwner={isOwner} />
      <main data-behind-menu className="flex-1 min-w-0 ml-[var(--admin-side)] pb-[var(--admin-bar)]">
        <Outlet />
      </main>
      <AdminBottomBar groups={groups} isOwner={isOwner} />
    </div>
  );
}
