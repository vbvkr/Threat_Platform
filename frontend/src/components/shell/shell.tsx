"use client";

import { AnimatePresence, motion } from "framer-motion";
import { ChevronRight, Menu as MenuIcon, PanelLeftClose, PanelLeftOpen, PlugZap, Search, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Tip } from "@/components/ui/overlay";
import { OFFLINE, useGet } from "@/lib/api";
import { compact } from "@/lib/format";
import { ONLINE_DEMO, REPOSITORY } from "@/lib/online-demo";
import { cn } from "@/lib/utils";

import { Activity } from "./activity";
import { CommandPalette } from "./command-palette";
import { currentItem, NAVIGATION } from "./navigation";

const Crumb = createContext<(label: string | undefined) => void>(() => {});

/** Static pages have a slash at the end of their address. */
const usePath = () => usePathname().replace(/(.)\/$/, "$1");

/** Detail pages name the open record in the breadcrumb and in the tab title. */
export function useCrumb(label: string | undefined) {
  const set = useContext(Crumb);
  useEffect(() => {
    set(label);
    return () => set(undefined);
  }, [label, set]);
}

function Mark() {
  return (
    <svg viewBox="0 0 24 24" className="size-6 shrink-0" aria-hidden>
      <path d="M3 12a9 9 0 0 1 9-9" fill="none" stroke="#38bdd8" strokeWidth="2" strokeLinecap="round" />
      <path d="M7.2 12A4.8 4.8 0 0 1 12 7.2" fill="none" stroke="#38bdd8" strokeWidth="2" strokeLinecap="round" opacity=".7" />
      <circle cx="12" cy="12" r="1.9" fill="#e8edf0" />
      <path d="M12 21a9 9 0 0 0 9-9" fill="none" stroke="#4c8dff" strokeWidth="2" strokeLinecap="round" />
      <path d="M13.4 13.4 18.2 18.2" stroke="#e8edf0" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  );
}

function Sidebar({ collapsed, onNavigate }: { collapsed: boolean; onNavigate?: () => void }) {
  const path = usePath();
  const active = currentItem(path);
  const fresh = useGet("/api/v1/alerts", { params: { query: { status: "new", page_size: 1 } } }, { refetchInterval: 15_000 });
  return (
    <nav aria-label="Main" className="flex-1 overflow-y-auto overflow-x-hidden px-2 pb-6 pt-1 [scrollbar-width:none]">
      {NAVIGATION.map((section) => (
        <div key={section.group} className="mt-4 first:mt-2">
          {collapsed ? <div className="mx-2 mb-2 h-px bg-line" /> : <p className="mb-1 px-2 text-2xs font-medium text-dim/90">{section.group}</p>}
          <ul className="space-y-px">
            {section.items.map((item) => {
              const on = active?.href === item.href;
              const Icon = item.icon;
              const alerts = item.href === "/alerts" ? (fresh.data?.total ?? 0) : 0;
              const link = (
                <Link href={item.href} aria-current={on ? "page" : undefined} aria-label={collapsed ? item.label : undefined} onClick={onNavigate}
                  className={cn("group relative flex h-8 items-center gap-2.5 rounded-md px-2 text-sm text-soft transition-colors hover:bg-raised hover:text-ink", on && "bg-raised font-medium text-ink", collapsed && "justify-center")}>
                  {on && <motion.span layoutId={onNavigate ? "nav-mobile" : "nav"} className="absolute -left-2 bottom-1.5 top-1.5 w-0.5 rounded-r bg-accent" transition={{ duration: 0.18 }} />}
                  <Icon className={cn("size-4 shrink-0 text-dim transition-colors group-hover:text-soft", on && "text-accent group-hover:text-accent")} strokeWidth={1.75} aria-hidden />
                  {!collapsed && <span className="truncate">{item.label}</span>}
                  {alerts > 0 && (collapsed ? <span className="absolute right-1.5 top-1.5 size-1.5 rounded-full bg-accent" /> : <span className="ml-auto rounded-sm bg-accent/12 px-1.5 text-2xs font-medium text-[#86dcec] num" title="New alerts">{compact(alerts)}</span>)}
                </Link>
              );
              return <li key={item.href}>{collapsed ? <Tip text={item.label} side="right">{link}</Tip> : link}</li>;
            })}
          </ul>
        </div>
      ))}
    </nav>
  );
}

export function Shell({ children, defaultCollapsed }: { children: ReactNode; defaultCollapsed: boolean }) {
  const path = usePath();
  const [collapsed, setCollapsed] = useState(defaultCollapsed);
  const [mobile, setMobile] = useState(false);
  const [palette, setPalette] = useState(false);
  const [crumb, setCrumb] = useState<string>();
  const item = currentItem(path);
  const overview = useGet("/api/v1/jobs", { params: { query: { page_size: 8 } } }, { refetchInterval: (q) => (q.state.data?.items.some((j) => j.status === "running" || j.status === "pending") ? 2500 : 12_000) });
  const offline = overview.error?.code === OFFLINE;

  const toggle = () => {
    document.cookie = `tp-sidebar=${collapsed ? "open" : "collapsed"};path=/;max-age=31536000;samesite=lax`;
    setCollapsed(!collapsed);
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPalette((p) => !p);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const title = [crumb, item?.label].filter(Boolean).join(" · ");
  useEffect(() => {
    document.title = title ? `${title} · ThreatPlatform` : "ThreatPlatform";
  }, [title]);

  const brand = useMemo(() => (
    <Link href="/" className="flex items-center gap-2.5 rounded-md px-1" aria-label="ThreatPlatform, Command Centre">
      <Mark />
      {!collapsed && <span className="text-[0.9375rem] font-semibold tracking-tight">ThreatPlatform</span>}
    </Link>
  ), [collapsed]);

  return (
    <Crumb.Provider value={setCrumb}>
      <a href="#main" className="sr-only z-[90] rounded-md bg-accent px-3 py-2 text-sm font-medium text-[#04212a] focus:not-sr-only focus:fixed focus:left-3 focus:top-3">Skip to content</a>
      <div className="flex min-h-dvh">
        <aside className={cn("sticky top-0 hidden h-dvh shrink-0 flex-col border-r bg-base transition-[width] duration-200 lg:flex", collapsed ? "w-14" : "w-60")}>
          <div className={cn("flex h-13 shrink-0 items-center border-b px-3", collapsed && "justify-center px-0")}>{brand}</div>
          <Sidebar collapsed={collapsed} />
          <div className={cn("border-t p-2", collapsed && "flex justify-center")}>
            <Tip text={collapsed ? "Expand navigation" : undefined} side="right">
              <Button variant="ghost" size={collapsed ? "icon" : "md"} onClick={toggle} aria-label={collapsed ? "Expand navigation" : "Collapse navigation"} className={cn(!collapsed && "w-full justify-start px-2 text-dim")}>
                {collapsed ? <PanelLeftOpen /> : <><PanelLeftClose />Collapse</>}
              </Button>
            </Tip>
          </div>
        </aside>

        <AnimatePresence>
          {mobile && (
            <motion.div className="fixed inset-0 z-50 lg:hidden" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.15 }}>
              <button type="button" aria-label="Close navigation" className="absolute inset-0 bg-black/65" onClick={() => setMobile(false)} />
              <motion.aside role="dialog" aria-modal="true" aria-label="Navigation" onKeyDown={(e) => e.key === "Escape" && setMobile(false)} initial={{ x: -260 }} animate={{ x: 0 }} exit={{ x: -260 }} transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }} className="absolute inset-y-0 left-0 flex w-64 flex-col border-r bg-base">
                <div className="flex h-13 items-center justify-between border-b px-3">
                  <span className="flex items-center gap-2.5 text-[0.9375rem] font-semibold tracking-tight"><Mark />ThreatPlatform</span>
                  <Button variant="ghost" size="icon-sm" autoFocus aria-label="Close navigation" onClick={() => setMobile(false)}><X /></Button>
                </div>
                <Sidebar collapsed={false} onNavigate={() => setMobile(false)} />
              </motion.aside>
            </motion.div>
          )}
        </AnimatePresence>

        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-30 flex h-13 items-center gap-3 border-b bg-bg/92 px-4 backdrop-blur-md lg:px-6">
            <Button variant="ghost" size="icon" className="-ml-1.5 lg:hidden" aria-label="Open navigation" onClick={() => setMobile(true)}><MenuIcon /></Button>
            <nav aria-label="Breadcrumb" className="flex min-w-0 flex-1 items-center gap-1.5 text-sm">
              {item && item.href !== "/" && <span className="hidden shrink-0 text-dim xl:inline">{item.group}</span>}
              {item && item.href !== "/" && <ChevronRight className="hidden size-3 shrink-0 text-dim/60 xl:inline" aria-hidden />}
              {item && (crumb || path !== item.href ? <Link href={item.href} className="shrink-0 text-dim hover:text-ink">{item.label}</Link> : <span className="truncate font-medium text-ink" aria-current="page">{item.label}</span>)}
              {crumb && <><ChevronRight className="size-3 shrink-0 text-dim/60" aria-hidden /><span className="truncate font-medium text-ink" aria-current="page">{crumb}</span></>}
            </nav>
            <button type="button" onClick={() => setPalette(true)} className="flex h-8 items-center gap-2 rounded-md border border-line-strong bg-base px-2.5 text-sm text-dim transition-colors hover:border-[#3a4a54] hover:text-soft md:w-64" aria-label="Search pages, addresses and records">
              <Search className="size-3.5" aria-hidden />
              <span className="hidden flex-1 text-left md:inline">Search or jump to</span>
              <kbd className="hidden rounded-sm border border-line-strong bg-raised px-1 font-sans text-2xs md:inline">Ctrl K</kbd>
            </button>
            <Activity jobs={overview.data?.items} offline={offline} />
          </header>
          {offline && (
            <div role="alert" className="flex items-center gap-2 border-b border-critical/30 bg-critical/10 px-6 py-2 text-sm text-ink">
              <PlugZap className="size-4 shrink-0 text-critical" aria-hidden />
              The analysis server does not answer. Data on screen may be out of date; the page reconnects by itself.
            </div>
          )}
          {ONLINE_DEMO && (
            <p className="border-b border-accent/25 bg-accent/[0.06] px-4 py-2 text-sm text-soft lg:px-6">
              Online demonstration with recorded results of a generated laboratory capture. It is read only.{" "}
              <a href={REPOSITORY} className="text-accent hover:underline">Source code and installation</a>
            </p>
          )}
          <main id="main" tabIndex={-1} className="mx-auto w-full max-w-[112rem] flex-1 space-y-5 px-4 py-5 focus:outline-none lg:px-6">{children}</main>
        </div>
      </div>
      <CommandPalette open={palette} onOpenChange={setPalette} />
    </Crumb.Provider>
  );
}
