"use client";

import type { SearchHit } from "@tenderpulse/api-client";
import { useQuery } from "@tanstack/react-query";
import { Command } from "cmdk";
import { Dialog as DialogP } from "radix-ui";
import { Building2, FileText, Keyboard, Moon, Plus, Search, Sparkles, Sun, Users } from "lucide-react";
import { useTheme } from "next-themes";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { NAV } from "./nav";

export function CommandPalette({
  open,
  onOpenChange,
  onShortcuts,
  onAssistant,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onShortcuts: () => void;
  onAssistant: (q?: string) => void;
}) {
  const router = useRouter();
  const { resolvedTheme, setTheme } = useTheme();
  const [q, setQ] = useState("");
  const [debounced, setDebounced] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setDebounced(q), 180);
    return () => clearTimeout(t);
  }, [q]);
  useEffect(() => {
    if (!open) setQ("");
  }, [open]);

  const search = useQuery({
    queryKey: ["search", debounced],
    queryFn: () => api.get<SearchHit[]>("/search", { q: debounced }),
    enabled: open && debounced.trim().length >= 2,
  });

  const go = (href: string) => {
    onOpenChange(false);
    router.push(href);
  };
  const icon = { tender: FileText, competitor: Users, buyer: Building2 } as const;
  const hrefFor = (h: SearchHit) =>
    h.type === "tender" ? `/tenders/${h.id}` : h.type === "competitor" ? `/competitors/${h.id}` : `/tenders?buyer=${h.id}`;

  return (
    <DialogP.Root open={open} onOpenChange={onOpenChange}>
      <DialogP.Portal>
        <DialogP.Overlay className="fixed inset-0 z-50 bg-slate-950/50 animate-in" />
        <DialogP.Content className="fixed left-1/2 top-[12vh] z-50 w-[calc(100%-2rem)] max-w-xl -translate-x-1/2 overflow-hidden rounded-[var(--radius-card)] border border-border bg-card shadow-2xl animate-in">
          <DialogP.Title className="sr-only">Command palette</DialogP.Title>
          <DialogP.Description className="sr-only">Search tenders, competitors and buyers, jump to pages or run actions</DialogP.Description>
          <Command shouldFilter={false} loop className="flex flex-col">
            <div className="flex items-center gap-2 border-b border-border px-3">
              <Search className="size-4 text-muted-foreground" aria-hidden />
              <Command.Input
                value={q}
                onValueChange={setQ}
                placeholder="Search tenders, competitors, buyers… or type a command"
                className="h-12 flex-1 bg-transparent text-md outline-none placeholder:text-muted-foreground"
                aria-label="Search"
              />
            </div>
            <Command.List className="max-h-[60vh] overflow-y-auto p-1.5 [&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-xs [&_[cmdk-group-heading]]:font-medium [&_[cmdk-group-heading]]:text-muted-foreground">
              <Command.Empty className="px-3 py-6 text-center text-sm text-muted-foreground">
                {search.isFetching ? "Searching…" : "No matches."}
              </Command.Empty>
              {q.trim().length >= 2 && (
                <Command.Group heading="Ask">
                  <Item onSelect={() => { onOpenChange(false); onAssistant(q); }} icon={<Sparkles />}>
                    Ask TenderPulse: “{q}”
                  </Item>
                </Command.Group>
              )}
              {!!search.data?.length && (
                <Command.Group heading="Results">
                  {search.data.map((h) => {
                    const Icon = icon[h.type];
                    return (
                      <Item key={`${h.type}-${h.id}`} onSelect={() => go(hrefFor(h))} icon={<Icon />}>
                        <span className="min-w-0 flex-1">
                          <span className="block truncate">{h.title}</span>
                          {h.subtitle && <span className="block truncate text-xs text-muted-foreground">{h.subtitle}</span>}
                        </span>
                        <span className="text-xs capitalize text-muted-foreground">{h.type}</span>
                      </Item>
                    );
                  })}
                </Command.Group>
              )}
              {q.trim().length < 2 && (
                <>
                  <Command.Group heading="Go to">
                    {NAV.map((n) => (
                      <Item key={n.href} onSelect={() => go(n.href)} icon={<n.icon />}>
                        {n.label}
                      </Item>
                    ))}
                    <Item onSelect={() => go("/notifications")} icon={<FileText />}>
                      Notifications
                    </Item>
                    <Item onSelect={() => go("/help")} icon={<FileText />}>
                      Help
                    </Item>
                  </Command.Group>
                  <Command.Group heading="Actions">
                    <Item onSelect={() => go("/alerts?new=1")} icon={<Plus />}>
                      New alert
                    </Item>
                    <Item onSelect={() => { onOpenChange(false); onAssistant(); }} icon={<Sparkles />}>
                      Ask TenderPulse (AI assistant)
                    </Item>
                    <Item onSelect={() => go("/tenders?tab=live&deadline=7d&tracked=true")} icon={<FileText />}>
                      Tracked tenders closing in 7 days
                    </Item>
                    <Item onSelect={() => { setTheme(resolvedTheme === "dark" ? "light" : "dark"); onOpenChange(false); }} icon={resolvedTheme === "dark" ? <Sun /> : <Moon />}>
                      Toggle dark mode
                    </Item>
                    <Item onSelect={() => { onOpenChange(false); onShortcuts(); }} icon={<Keyboard />}>
                      Keyboard shortcuts
                    </Item>
                  </Command.Group>
                </>
              )}
            </Command.List>
          </Command>
        </DialogP.Content>
      </DialogP.Portal>
    </DialogP.Root>
  );
}

function Item({ children, onSelect, icon }: { children: React.ReactNode; onSelect: () => void; icon: React.ReactNode }) {
  return (
    <Command.Item
      onSelect={onSelect}
      className="flex cursor-pointer items-center gap-2.5 rounded-md px-2 py-2 text-base data-[selected=true]:bg-muted [&_svg]:size-4 [&_svg]:shrink-0 [&_svg]:text-muted-foreground"
    >
      {icon}
      {children}
    </Command.Item>
  );
}
