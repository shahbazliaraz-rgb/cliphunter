"use client";
import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { motion } from "framer-motion";
import { useTheme } from "next-themes";
import {
  LayoutDashboard, Library, Download, Search, Shapes, Settings, Moon, Sun, Plus, Crosshair, Loader2, Wifi, WifiOff, PanelLeftClose, PanelLeft,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Tip } from "@/components/ui/tooltip";
import { api, type Job } from "@/lib/api";
import { useConnected, useLiveEvents } from "@/lib/events";
import { ImportDialog } from "@/components/import-dialog";

const NAV = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/library", label: "Library", icon: Library },
  { href: "/exports", label: "Exports", icon: Download },
  { href: "/search", label: "Search", icon: Search },
  { href: "/assets", label: "Brand kit", icon: Shapes },
  { href: "/settings", label: "Settings", icon: Settings },
];

function Logo({ compact }: { compact?: boolean }) {
  return (
    <Link href="/" className="flex items-center gap-2.5 px-1">
      <div className="relative grid size-8 place-items-center rounded-lg bg-gradient-to-br from-primary to-fuchsia-500 shadow-lg shadow-primary/30">
        <Crosshair className="size-4.5 text-white" strokeWidth={2.5} />
      </div>
      {!compact && (
        <span className="text-[15px] font-bold tracking-tight">
          Clip<span className="text-primary">Hunter</span>
        </span>
      )}
    </Link>
  );
}

function ActiveJobs() {
  const [jobs, setJobs] = React.useState<Job[]>([]);
  const load = React.useCallback(() => api.get<Job[]>("/api/jobs?active=true").then(setJobs).catch(() => {}), []);
  React.useEffect(() => {
    load();
  }, [load]);
  useLiveEvents(() => load(), (e) => e.event.startsWith("job.") || e.event === "project.created");
  if (!jobs.length) return null;
  const labels: Record<string, string> = { process: "Analyzing", export: "Rendering", batch: "Zipping", content: "Writing copy", thumbnails: "Thumbnails" };
  const counts = jobs.reduce<Record<string, number>>((a, j) => ((a[j.kind] = (a[j.kind] || 0) + 1), a), {});
  return (
    <Link href="/exports" className="flex items-center gap-2 rounded-full border bg-card/60 px-3 py-1 text-xs text-muted-foreground hover:text-foreground">
      <Loader2 className="size-3.5 animate-spin text-primary" />
      {Object.entries(counts).map(([k, n]) => `${labels[k] ?? k}${n > 1 ? ` ×${n}` : ""}`).join(" · ")}
    </Link>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const path = usePathname();
  const { resolvedTheme, setTheme } = useTheme();
  const connected = useConnected();
  const [collapsed, setCollapsed] = React.useState(false);
  const [mounted, setMounted] = React.useState(false);
  React.useEffect(() => setMounted(true), []);
  const editor = /^\/projects\/[^/]+/.test(path);
  React.useEffect(() => {
    setCollapsed(editor || localStorage.getItem("ch-collapsed") === "1");
  }, [editor]);

  const isActive = (href: string) => (href === "/" ? path === "/" : path.startsWith(href) || (href === "/library" && path.startsWith("/projects")));

  return (
    <div className="flex h-dvh overflow-hidden">
      <aside
        className={cn(
          "hidden shrink-0 flex-col border-r bg-panel/80 backdrop-blur transition-[width] duration-200 md:flex",
          collapsed ? "w-[60px]" : "w-[220px]",
        )}
      >
        <div className={cn("flex h-14 items-center", collapsed ? "justify-center" : "px-4")}>
          <Logo compact={collapsed} />
        </div>
        <div className={cn("px-3 pb-2", collapsed && "px-2")}>
          <ImportDialog listenDrop>
            <Button variant="glow" className={cn("w-full", collapsed && "px-0")} size={collapsed ? "icon" : "default"}>
              <Plus className="size-4" />
              {!collapsed && "New project"}
            </Button>
          </ImportDialog>
        </div>
        <nav className={cn("flex flex-1 flex-col gap-0.5 p-3 pt-2", collapsed && "items-center px-2")}>
          {NAV.map((n) => {
            const active = isActive(n.href);
            const link = (
              <Link
                key={n.href}
                href={n.href}
                className={cn(
                  "relative flex h-9 items-center gap-3 rounded-lg px-3 text-sm font-medium transition-colors",
                  collapsed && "w-10 justify-center px-0",
                  active ? "text-foreground" : "text-muted-foreground hover:bg-accent/50 hover:text-foreground",
                )}
              >
                {active && (
                  <motion.span layoutId="nav-active" className="absolute inset-0 -z-0 rounded-lg bg-accent" transition={{ type: "spring", bounce: 0.15, duration: 0.4 }} />
                )}
                <n.icon className={cn("relative z-10 size-4", active && "text-primary")} />
                {!collapsed && <span className="relative z-10">{n.label}</span>}
              </Link>
            );
            return collapsed ? (
              <Tip key={n.href} content={n.label} side="right">
                {link}
              </Tip>
            ) : (
              link
            );
          })}
        </nav>
        <div className={cn("flex items-center gap-1 border-t p-3", collapsed ? "flex-col" : "justify-between")}>
          <Tip content={connected ? "Live updates connected" : "Reconnecting to the server…"} side="right">
            <div className={cn("flex items-center gap-1.5 text-xs", connected ? "text-success" : "text-warning")}>
              {connected ? <Wifi className="size-3.5" /> : <WifiOff className="size-3.5" />}
              {!collapsed && (connected ? "Live" : "Offline")}
            </div>
          </Tip>
          <div className={cn("flex items-center gap-1", collapsed && "flex-col")}>
            <Tip content="Toggle theme" side="right">
              <Button variant="ghost" size="icon-sm" onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}>
                {mounted && resolvedTheme === "dark" ? <Sun /> : <Moon />}
              </Button>
            </Tip>
            <Tip content={collapsed ? "Expand sidebar" : "Collapse sidebar"} side="right">
              <Button
                variant="ghost"
                size="icon-sm"
                onClick={() => {
                  localStorage.setItem("ch-collapsed", collapsed ? "0" : "1");
                  setCollapsed(!collapsed);
                }}
              >
                {collapsed ? <PanelLeft /> : <PanelLeftClose />}
              </Button>
            </Tip>
          </div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        {/* mobile top bar */}
        <header className="flex h-14 items-center justify-between gap-2 border-b bg-panel/80 px-4 backdrop-blur md:hidden">
          <Logo />
          <div className="flex items-center gap-1">
            <ImportDialog>
              <Button size="icon-sm" variant="glow"><Plus /></Button>
            </ImportDialog>
            <Button variant="ghost" size="icon-sm" onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}>
              {mounted && resolvedTheme === "dark" ? <Sun /> : <Moon />}
            </Button>
          </div>
        </header>
        <div className="pointer-events-none fixed right-4 top-3 z-40 hidden md:block">
          <div className="pointer-events-auto">
            <ActiveJobs />
          </div>
        </div>
        <main className="min-h-0 flex-1 overflow-y-auto pb-16 md:pb-0">{children}</main>
        {/* mobile bottom nav */}
        <nav className="fixed inset-x-0 bottom-0 z-40 flex h-14 items-center justify-around border-t bg-panel/95 backdrop-blur md:hidden">
          {NAV.slice(0, 5).map((n) => (
            <Link key={n.href} href={n.href} className={cn("flex flex-col items-center gap-0.5 text-[10px]", isActive(n.href) ? "text-primary" : "text-muted-foreground")}>
              <n.icon className="size-4.5" />
              {n.label}
            </Link>
          ))}
        </nav>
      </div>
    </div>
  );
}
