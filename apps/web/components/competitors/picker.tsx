"use client";

import type { CompetitorListItem, Page } from "@tenderpulse/api-client";
import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { useState } from "react";
import { Input } from "@/components/ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/primitives";
import { api } from "@/lib/api";

/** Async competitor search (includes Enertech). */
export function CompetitorPicker({
  onPick,
  trigger,
  exclude = [],
}: {
  onPick: (c: { id: string; name: string }) => void;
  trigger: React.ReactNode;
  exclude?: string[];
}) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const res = useQuery({
    queryKey: ["competitors", "pick", q],
    queryFn: () => api.get<Page<CompetitorListItem>>("/competitors", { q, include_us: true, page_size: 12, sort: "participated" }),
    enabled: open,
  });
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>{trigger}</PopoverTrigger>
      <PopoverContent className="w-80 p-2">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" aria-hidden />
          <Input autoFocus className="h-8 pl-7 text-sm" placeholder="Search bidders…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search bidders" />
        </div>
        <ul className="mt-2 max-h-64 overflow-auto" role="listbox" aria-label="Bidders">
          {res.data?.items
            .filter((c) => !exclude.includes(c.id))
            .map((c) => (
              <li key={c.id}>
                <button
                  type="button"
                  className="flex w-full items-center justify-between gap-2 rounded px-2 py-1.5 text-left text-sm hover:bg-muted"
                  onClick={() => {
                    onPick({ id: c.id, name: c.name });
                    setOpen(false);
                    setQ("");
                  }}
                >
                  <span className="truncate">
                    {c.name}
                    {c.is_us && <span className="ml-1 text-xs font-semibold text-primary-text">(us)</span>}
                  </span>
                  <span className="num shrink-0 text-xs text-muted-foreground">{c.participated} bids</span>
                </button>
              </li>
            ))}
          {res.data?.items.length === 0 && <li className="px-2 py-1.5 text-xs text-muted-foreground">No bidders found</li>}
        </ul>
      </PopoverContent>
    </Popover>
  );
}
