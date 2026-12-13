import { useEffect, useRef, useState } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { CaretDown, CaretLeft, CaretRight, SignOut, X } from "@phosphor-icons/react";
import { forgetUnsaved, okToLeave } from "../hooks/useUnsavedChanges";
import { useAuth } from "../hooks/useAuth";
import { currentBranch, pickBranch } from "../api/client";
import { useSidebar } from "../context/SidebarContext";
import { activeGroupId, DAILY, type NavGroup } from "../utils/adminNav";
import AdminNavIcon from "./icons/AdminNavIcon";
import { ThemeToggle } from "./ThemeToggle";

// Roasted Coffee as a literal: index.css repaints bg-coffee-brown to the sidebar's own colour in dark mode.
const ACTIVE = "bg-[#6F4E37] text-cream font-semibold";
const IDLE = "hover:bg-white/10";

/** The one admin menu: daily jobs on top, the rest in folded groups. Slides over the page on phones. */
export default function Sidebar({ groups, isOwner }: { groups: NavGroup[]; isOwner: boolean }) {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const { logout } = useAuth();
  const { isCollapsed, toggleCollapse, isMobileOpen, setMobileOpen } = useSidebar();
  const marys = currentBranch() === "mk";
  // The icon rail is a laptop thing: the phone menu always opens in full.
  const rail = isCollapsed && !isMobileOpen;

  const activeGroup = activeGroupId(groups, pathname);
  const [openGroup, setOpenGroup] = useState(activeGroup);
  // A group picked from the rail unfolds the menu until a page is chosen, then the rail comes back.
  const [peeking, setPeeking] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    setOpenGroup(activeGroup);
    setMobileOpen(false); // the phone's Back button changes the page without tapping a link
    if (peeking) {
      setPeeking(false);
      toggleCollapse();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pathname]);

  // On a short screen the open group can sit below the fold.
  useEffect(() => {
    menuRef.current?.querySelector("[data-open]")?.scrollIntoView({ block: "nearest" });
  }, [openGroup, rail]);

  // While it covers the page the menu is a dialog: focus moves in, the rest can't be reached or scrolled.
  useEffect(() => {
    if (!isMobileOpen) return;
    const close = () => setMobileOpen(false);
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") close(); };
    const laptop = window.matchMedia("(min-width: 1024px)");
    const behind = document.querySelectorAll("[data-behind-menu]");
    behind.forEach(el => el.setAttribute("inert", ""));
    document.documentElement.style.overflow = "hidden";
    menuRef.current?.querySelector("nav")?.scrollTo(0, 0); // daily jobs and the branch switch first
    closeRef.current?.focus();
    window.addEventListener("keydown", onKey);
    laptop.addEventListener("change", close);
    return () => {
      behind.forEach(el => el.removeAttribute("inert"));
      document.documentElement.style.overflow = "";
      document.getElementById("admin-more")?.focus();
      window.removeEventListener("keydown", onKey);
      laptop.removeEventListener("change", close);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isMobileOpen]);

  const pickGroup = (id: string) => {
    if (rail) {
      setPeeking(true);
      toggleCollapse();
      setOpenGroup(id);
    } else {
      setOpenGroup(open => (open === id ? null : id));
    }
  };

  const row = `w-full flex items-center rounded-lg min-h-11 lg:min-h-10 pointer-coarse:min-h-12 transition-colors ${rail ? "justify-center" : "gap-3 px-3 text-[0.9375rem] whitespace-nowrap"}`;
  const closeMobile = () => setMobileOpen(false);

  return (
    <>
      {isMobileOpen && (
        <div className="fixed inset-0 bg-black/50 z-[45] lg:hidden" onClick={closeMobile} aria-hidden="true" />
      )}

      <div
        id="admin-menu"
        ref={menuRef}
        {...(isMobileOpen && { role: "dialog", "aria-modal": true, "aria-label": "Menu" })}
        className={`
          bg-coffee-dark text-cream h-dvh fixed left-0 top-0 flex flex-col shadow-lg z-50
          duration-[250ms] ease-[var(--ease-settle)] motion-reduce:transition-none lg:transition-none w-72
          ${isMobileOpen ? "transition-transform translate-x-0" : "transition-[transform,visibility] -translate-x-full invisible lg:visible lg:translate-x-0"}
          ${isCollapsed ? "lg:w-20" : "lg:w-60"}
        `}
      >
        <div className={`h-20 shrink-0 flex items-center gap-3 border-b border-coffee-light relative ${rail ? "justify-center" : "px-6"}`}>
          <img src="/logos/logo_cream.png" alt="" className="object-contain shrink-0 w-10 h-10" />
          {!rail && (
            <span className="flex-1 min-w-0 font-heading text-xl tracking-[0.12em] leading-tight truncate">
              {marys ? "Mary's Kitchen" : "Lily Cafe"}
            </span>
          )}
          <button
            type="button"
            onClick={() => { setPeeking(false); toggleCollapse(); }}
            className="hidden lg:flex after:absolute after:-inset-2.5 absolute -right-3 top-1/2 -translate-y-1/2 w-6 h-6 bg-coffee-brown border border-coffee-light rounded-full items-center justify-center text-cream hover:bg-coffee-light transition-colors z-50 shadow-md"
            aria-label={isCollapsed ? "Expand menu" : "Collapse menu"}
            title={isCollapsed ? "Expand menu" : "Collapse menu"}
          >
            {isCollapsed ? <CaretRight size={14} weight="bold" /> : <CaretLeft size={14} weight="bold" />}
          </button>
          <button
            ref={closeRef}
            type="button"
            onClick={closeMobile}
            className="lg:hidden w-11 h-11 -mr-3 flex items-center justify-center rounded-full hover:bg-white/10 transition-colors"
            aria-label="Close menu"
          >
            <X size={20} weight="bold" />
          </button>
        </div>

        <nav aria-label="Admin" className="flex-1 py-3 space-y-0.5 overflow-y-auto overscroll-contain overflow-x-hidden px-3">
          {rail ? (
            <div className="mb-2 rounded-md border border-coffee-light py-1 text-center text-xs font-semibold">
              {marys ? "Mary's" : "Lily"}
            </div>
          ) : isOwner && (
            <div role="group" aria-label="Branch" className="grid grid-cols-2 rounded-lg border border-coffee-light overflow-hidden text-sm mb-3">
              {([["lily", "Lily Cafe"], ["mk", "Mary's"]] as const).map(([b, label]) => {
                const on = marys === (b === "mk");
                return (
                  <button key={b} type="button" aria-pressed={on} onClick={() => {
                      if (on || !okToLeave()) return;
                      // Or the reload asks again, and cancelling that would leave this form open on the other branch.
                      forgetUnsaved();
                      pickBranch(b);
                    }}
                    className={`px-2 min-h-11 lg:min-h-10 ${on ? ACTIVE : IDLE}`}>
                    {label}
                  </button>
                );
              })}
            </div>
          )}

          {groups.map(group => {
            const daily = group.id === DAILY;
            // A group of one is just that page, under the group's icon.
            const single = !daily && group.pages.length === 1;
            const pages = single ? [{ ...group.pages[0], icon: group.icon }] : group.pages;
            const open = daily || single || (!rail && openGroup === group.id);
            const holdsPage = activeGroup === group.id;
            return (
              <div key={group.id} data-open={(!daily && open && openGroup === group.id) || undefined} className={daily ? "pb-2 mb-2 border-b border-coffee-light space-y-0.5" : "space-y-0.5"}>
                {daily && !rail && <div className="px-3 pb-1 text-xs text-cream/80">{group.label}</div>}
                {!daily && !single && (
                  <button
                    type="button"
                    aria-expanded={open}
                    aria-current={holdsPage && !open ? "true" : undefined}
                    aria-label={rail ? group.label : undefined}
                    title={rail ? group.label : undefined}
                    onClick={() => pickGroup(group.id)}
                    className={`${row} text-left ${IDLE} ${holdsPage && !open ? "font-semibold ring-1 ring-inset ring-cream/60" : ""}`}
                  >
                    <AdminNavIcon name={group.icon!} />
                    {!rail && <span className="flex-1">{group.label}</span>}
                    {!rail && <CaretDown size={14} weight="bold" aria-hidden="true" className={`transition-transform motion-reduce:transition-none ${open ? "rotate-180" : ""}`} />}
                  </button>
                )}
                {open && pages.map(page => (
                  <NavLink
                    key={page.to}
                    to={page.to}
                    onClick={closeMobile}
                    aria-label={rail ? page.label : undefined}
                    title={rail ? page.label : undefined}
                    className={({ isActive }) => `${row} ${page.icon ? "" : "pl-[2.875rem]"} ${isActive ? ACTIVE : IDLE}`}
                  >
                    {page.icon && <AdminNavIcon name={page.icon} />}
                    {!rail && <span>{page.label}</span>}
                  </NavLink>
                ))}
              </div>
            );
          })}
        </nav>

        <div className={`shrink-0 flex items-center gap-3 border-t border-coffee-light px-4 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] ${rail ? "flex-col" : ""}`}>
          <ThemeToggle />
          <button
            type="button"
            onClick={() => { if (!okToLeave()) return; logout(); navigate("/login", { replace: true }); }}
            aria-label={rail ? "Logout" : undefined}
            title={rail ? "Logout" : undefined}
            className={`${row} flex-1 ${IDLE}`}
          >
            <SignOut size={22} weight="duotone" aria-hidden="true" />
            {!rail && <span className="font-medium">Logout</span>}
          </button>
        </div>
      </div>
    </>
  );
}
