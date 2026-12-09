"use client";

import type { NotificationPage } from "@tenderpulse/api-client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bell,
  ChevronsLeft,
  ChevronsRight,
  CircleHelp,
  LogOut,
  Menu as MenuIcon,
  Monitor,
  Moon,
  MoreHorizontal,
  Plus,
  Search,
  Sparkles,
  Sun,
  User,
} from "lucide-react";
import { useTheme } from "next-themes";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger } from "@/components/ui/overlays";
import { Avatar, Kbd, Popover, PopoverContent, PopoverTrigger, Tooltip } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { relative } from "@/lib/format";
import { useHotkeys, useLookups } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import { AssistantPanel } from "./assistant-panel";
import { CommandPalette } from "./command-palette";
import { MOBILE_NAV, NAV } from "./nav";

export function AppShell({ children }: { children: React.ReactNode }) {
  const [collapsed, setCollapsed] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [assistant, setAssistant] = useState<{ open: boolean; q?: string }>({ open: false });
  const [moreOpen, setMoreOpen] = useState(false);
  const pathname = usePathname();
  const lookups = useLookups();

  useEffect(() => {
    setCollapsed(localStorage.getItem("tp.sidebar") === "1");
  }, []);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  useHotkeys({
    "?": () => setShortcutsOpen(true),
    "/": () => {
      const el = document.querySelector<HTMLInputElement>("[data-page-search]");
      if (el) el.focus();
      else setPaletteOpen(true);
    },
  });

  const toggle = () => {
    setCollapsed((c) => {
      localStorage.setItem("tp.sidebar", c ? "0" : "1");
      return !c;
    });
  };
  const active = (href: string) => pathname === href || pathname.startsWith(href + "/");
  const queue = lookups.data?.queue_pending ?? 0;

  return (
    <div className="flex min-h-dvh">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-[60] focus:rounded focus:bg-card focus:px-3 focus:py-2">
        Skip to content
      </a>
      {/* Sidebar (desktop) */}
      <aside
        className={cn(
          "sticky top-0 hidden h-dvh shrink-0 flex-col border-r border-border bg-card transition-[width] duration-200 ease-out md:flex",
          collapsed ? "w-16" : "w-60",
        )}
      >
        <div className={cn("flex h-14 items-center gap-2 border-b border-border px-4", collapsed && "justify-center px-0")}>
          <Logo />
          {!collapsed && <span className="text-md font-semibold tracking-tight">TenderPulse</span>}
        </div>
        <nav aria-label="Main" className="flex-1 overflow-y-auto p-2">
          <ul className="flex flex-col gap-0.5">
            {NAV.map((n) => {
              const item = (
                <Link
                  href={n.href}
                  aria-current={active(n.href) ? "page" : undefined}
                  className={cn(
                    "group flex h-9 items-center gap-3 rounded-[var(--radius-input)] px-2.5 text-base font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground",
                    active(n.href) && "bg-primary-soft text-primary-text hover:bg-primary-soft hover:text-primary-text",
                    collapsed && "justify-center px-0",
                  )}
                >
                  <n.icon className="size-[18px] shrink-0" aria-hidden />
                  {!collapsed && <span className="flex-1 truncate">{n.label}</span>}
                  {"badge" in n && queue > 0 && (
                    <span
                      className={cn("num rounded-full bg-accent px-1.5 text-[11px] font-semibold text-accent-foreground", collapsed && "absolute ml-6 -mt-5")}
                      aria-label={`${queue} pending`}
                    >
                      {queue}
                    </span>
                  )}
                </Link>
              );
              return <li key={n.href}>{collapsed ? <Tooltip content={n.label} side="right">{item}</Tooltip> : item}</li>;
            })}
          </ul>
        </nav>
        <div className="border-t border-border p-2">
          <Button variant="ghost" size="sm" className={cn("w-full justify-start text-muted-foreground", collapsed && "justify-center")} onClick={toggle} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}>
            {collapsed ? <ChevronsRight /> : <ChevronsLeft />}
            {!collapsed && "Collapse"}
          </Button>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar
          onPalette={() => setPaletteOpen(true)}
          onShortcuts={() => setShortcutsOpen(true)}
          onAssistant={() => setAssistant({ open: true })}
          unread={lookups.data?.unread_notifications ?? 0}
        />
        <main id="main" className="mx-auto w-full max-w-[1440px] flex-1 px-4 pb-24 pt-5 md:px-6 md:pb-10">
          {children}
        </main>
      </div>

      {/* Bottom tab bar (mobile web) */}
      <nav aria-label="Mobile" className="fixed inset-x-0 bottom-0 z-40 flex h-16 border-t border-border bg-card md:hidden">
        {MOBILE_NAV.map((href) => {
          const n = NAV.find((x) => x.href === href)!;
          return (
            <Link
              key={href}
              href={href}
              aria-current={active(href) ? "page" : undefined}
              className={cn("flex flex-1 flex-col items-center justify-center gap-0.5 text-[11px] font-medium text-muted-foreground", active(href) && "text-primary-text")}
            >
              <n.icon className="size-5" aria-hidden />
              {n.label.replace("My ", "").replace("Bid ", "")}
            </Link>
          );
        })}
        <button type="button" onClick={() => setMoreOpen(true)} className="flex flex-1 flex-col items-center justify-center gap-0.5 text-[11px] font-medium text-muted-foreground">
          <MoreHorizontal className="size-5" aria-hidden />
          More
        </button>
      </nav>
      <Dialog open={moreOpen} onOpenChange={setMoreOpen}>
        <DialogContent title="More">
          <ul className="grid grid-cols-2 gap-2">
            {NAV.filter((n) => !(MOBILE_NAV as readonly string[]).includes(n.href)).map((n) => (
              <li key={n.href}>
                <Link href={n.href} onClick={() => setMoreOpen(false)} className="flex items-center gap-2 rounded-[var(--radius-input)] border border-border p-3 text-base hover:bg-muted">
                  <n.icon className="size-4 text-muted-foreground" /> {n.label}
                </Link>
              </li>
            ))}
          </ul>
        </DialogContent>
      </Dialog>

      <CommandPalette
        open={paletteOpen}
        onOpenChange={setPaletteOpen}
        onShortcuts={() => setShortcutsOpen(true)}
        onAssistant={(q) => setAssistant({ open: true, q })}
      />
      <ShortcutsDialog open={shortcutsOpen} onOpenChange={setShortcutsOpen} />
      <AssistantPanel open={assistant.open} initial={assistant.q} onOpenChange={(o) => setAssistant({ open: o })} />
    </div>
  );
}

function Logo() {
  return (
    <svg viewBox="0 0 64 64" className="size-7 shrink-0" aria-hidden>
      <rect width="64" height="64" rx="14" fill="#0F766E" />
      <path d="M10 34h10l5-12 8 24 6-16 4 4h11" fill="none" stroke="#fff" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="51" cy="18" r="5" fill="#F59E0B" />
    </svg>
  );
}

function TopBar({ onPalette, onShortcuts, onAssistant, unread }: { onPalette: () => void; onShortcuts: () => void; onAssistant: () => void; unread: number }) {
  const router = useRouter();
  return (
    <header className="sticky top-0 z-30 flex h-14 items-center gap-2 border-b border-border bg-card/90 px-3 backdrop-blur md:px-6">
      <div className="md:hidden">
        <Logo />
      </div>
      <button
        type="button"
        onClick={onPalette}
        className="flex h-9 min-w-0 flex-1 items-center gap-2 rounded-[var(--radius-input)] border border-input bg-background px-3 text-left text-base text-muted-foreground hover:border-muted-foreground md:max-w-md cursor-pointer"
        data-testid="global-search"
      >
        <Search className="size-4 shrink-0" aria-hidden />
        <span className="flex-1 truncate">Search tenders, competitors, buyers…</span>
        <Kbd className="hidden sm:inline-flex">Ctrl K</Kbd>
      </button>
      <div className="ml-auto flex items-center gap-1">
        <Tooltip content="Ask TenderPulse (AI)">
          <Button variant="ghost" size="icon" aria-label="Ask TenderPulse" onClick={onAssistant}>
            <Sparkles className="text-primary-text" />
          </Button>
        </Tooltip>
        <Button variant="primary" size="sm" className="hidden sm:inline-flex" onClick={() => router.push("/alerts?new=1")}>
          <Plus /> New alert
        </Button>
        <NotificationsBell unread={unread} />
        <ThemeToggle />
        <UserMenu onShortcuts={onShortcuts} />
      </div>
    </header>
  );
}

function NotificationsBell({ unread }: { unread: number }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const feed = useQuery({
    queryKey: ["notifications", "bell"],
    queryFn: () => api.get<NotificationPage>("/notifications", { page_size: 8 }),
    enabled: open,
  });
  const markAll = async () => {
    await api.post("/notifications/read-all");
    qc.invalidateQueries({ queryKey: ["notifications"] });
    qc.invalidateQueries({ queryKey: ["lookups"] });
  };
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button variant="ghost" size="icon" aria-label={unread ? `${unread > 9 ? "9+" : unread} unread notifications` : "Notifications"} className="relative">
          <Bell />
          {unread > 0 && (
            <span className="num absolute right-1 top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-danger px-1 text-[10px] font-bold text-white" aria-hidden>
              {unread > 9 ? "9+" : unread}
            </span>
          )}
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-96 p-0">
        <div className="flex items-center justify-between border-b border-border px-3 py-2">
          <p className="font-semibold">Notifications</p>
          <Button variant="link" size="sm" onClick={markAll}>
            Mark all read
          </Button>
        </div>
        <ul className="max-h-96 divide-y divide-border overflow-y-auto">
          {feed.isLoading && <li className="p-4 text-sm text-muted-foreground">Loading…</li>}
          {feed.data?.items.length === 0 && <li className="p-4 text-sm text-muted-foreground">You&apos;re all caught up.</li>}
          {feed.data?.items.map((n) => (
            <li key={n.id}>
              <Link
                href={n.link ?? "/notifications"}
                onClick={() => {
                  setOpen(false);
                  if (!n.read_at) api.post(`/notifications/${n.id}/read`).then(() => qc.invalidateQueries({ queryKey: ["lookups"] }));
                }}
                className="flex gap-2 px-3 py-2.5 hover:bg-muted"
              >
                <span className={cn("mt-1.5 size-2 shrink-0 rounded-full", n.read_at ? "bg-transparent" : "bg-primary")} aria-hidden />
                <span className="min-w-0">
                  <span className="block text-sm font-medium">{n.title}</span>
                  {n.body && <span className="line-clamp-2 block text-xs text-muted-foreground">{n.body}</span>}
                  <span className="text-xs text-muted-foreground">{relative(n.created_at)}</span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
        <Link href="/notifications" onClick={() => setOpen(false)} className="block border-t border-border px-3 py-2 text-center text-sm font-medium text-primary-text hover:bg-muted">
          View all
        </Link>
      </PopoverContent>
    </Popover>
  );
}

function ThemeToggle() {
  const { theme, setTheme } = useTheme();
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  const next = theme === "light" ? "dark" : theme === "dark" ? "system" : "light";
  const Icon = !mounted ? Monitor : theme === "light" ? Sun : theme === "dark" ? Moon : Monitor;
  return (
    <Tooltip content={`Theme: ${mounted ? theme : "system"} (click for ${next})`}>
      <Button variant="ghost" size="icon" aria-label={`Switch theme to ${next}`} onClick={() => setTheme(next)}>
        <Icon />
      </Button>
    </Tooltip>
  );
}

function UserMenu({ onShortcuts }: { onShortcuts: () => void }) {
  const { user, logout } = useAuth();
  const router = useRouter();
  return (
    <Menu>
      <MenuTrigger asChild>
        <button type="button" className="ml-1 rounded-full cursor-pointer">
          <span className="sr-only">Account menu</span>
          <Avatar name={user?.name} src={user?.avatar_url} className="size-8" />
        </button>
      </MenuTrigger>
      <MenuContent>
        <MenuLabel>
          <span className="block text-sm font-semibold text-foreground">{user?.name}</span>
          <span className="block">{user?.email}</span>
          <span className="mt-1 inline-block rounded bg-muted px-1.5 text-[11px] capitalize">{user?.role}</span>
        </MenuLabel>
        <MenuSeparator />
        <MenuItem onSelect={() => router.push("/settings/profile")}>
          <User /> Profile
        </MenuItem>
        <MenuItem onSelect={onShortcuts}>
          <MenuIcon /> Keyboard shortcuts
        </MenuItem>
        <MenuItem onSelect={() => router.push("/help")}>
          <CircleHelp /> Help
        </MenuItem>
        <MenuSeparator />
        <MenuItem onSelect={logout}>
          <LogOut /> Sign out
        </MenuItem>
      </MenuContent>
    </Menu>
  );
}

export const SHORTCUTS: [string, string][] = [
  ["Ctrl K", "Command palette / global search"],
  ["/", "Focus the search box on the page"],
  ["j / k", "Move down / up in lists"],
  ["Enter", "Open the selected tender"],
  ["t", "Track / untrack the selected tender"],
  ["e", "Export to Excel"],
  ["f", "Open filters"],
  ["?", "Show this help"],
];

export function ShortcutsDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="Keyboard shortcuts">
        <ul className="divide-y divide-border">
          {SHORTCUTS.map(([k, d]) => (
            <li key={k} className="flex items-center justify-between py-2">
              <span>{d}</span>
              <span className="flex gap-1">
                {k.split(" / ").map((x) => (
                  <Kbd key={x}>{x}</Kbd>
                ))}
              </span>
            </li>
          ))}
        </ul>
      </DialogContent>
    </Dialog>
  );
}
