"use client";

import type { CompetitorListItem, MergeSuggestion, Page } from "@tenderpulse/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, GitMerge, Scale, Search, Users } from "lucide-react";
import Link from "next/link";
import { parseAsInteger, parseAsString, useQueryStates } from "nuqs";
import { Suspense, useEffect, useState } from "react";
import { toast } from "sonner";
import { DemoBadge } from "@/components/tenders/chips";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Confirm } from "@/components/ui/overlays";
import { Badge, Card, Checkbox, Switch, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/primitives";
import { EmptyState, ErrorState, PageHeader, TableSkeleton } from "@/components/ui/states";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { dateOnly, num, pct } from "@/lib/format";
import { errMsg } from "@/lib/hooks";
import { cn } from "@/lib/utils";

const COLS = [
  { key: "name", label: "Bidder", numeric: false },
  { key: "participated", label: "Tenders bid", numeric: true },
  { key: "wins", label: "Wins", numeric: true },
  { key: "win_rate", label: "Win rate", numeric: true },
  { key: "discount", label: "Avg discount vs estimate", numeric: true },
  { key: null, label: "States active", numeric: true },
  { key: "last_seen", label: "Last seen", numeric: false },
] as const;

function MergeSuggestions() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["competitors", "merge"], queryFn: () => api.get<MergeSuggestion[]>("/competitors/merge-suggestions") });
  const [pending, setPending] = useState<{ target: { id: string; name: string }; source: { id: string; name: string } } | null>(null);
  const m = useMutation({
    mutationFn: (p: NonNullable<typeof pending>) => api.post("/competitors/merge", { target_id: p.target.id, source_ids: [p.source.id] }),
    onSuccess: (_r, p) => {
      toast.success(`Merged “${p.source.name}” into “${p.target.name}”`);
      qc.invalidateQueries({ queryKey: ["competitors"] });
      setPending(null);
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (!q.data) return <TableSkeleton rows={4} cols={3} />;
  if (!q.data.length) return <EmptyState icon={<GitMerge className="size-6" />} title="No likely duplicates" description="Bidder names that look like the same company (e.g. “Pvt Ltd” vs “Private Limited”) are suggested here." />;
  return (
    <>
      <ul className="grid gap-3 md:grid-cols-2">
        {q.data.map((s) => (
          <Card key={`${s.a_id}-${s.b_id}`} className="flex flex-col gap-3 p-4">
            <div className="flex items-center justify-between">
              <Badge tone={s.similarity >= 0.9 ? "success" : "warning"}>{Math.round(s.similarity * 100)}% similar</Badge>
            </div>
            <div className="flex flex-col gap-1 text-sm">
              <Link href={`/competitors/${s.a_id}`} className="font-medium hover:underline">
                {s.a_name}
              </Link>
              <ArrowDown className="size-3.5 text-muted-foreground" aria-hidden />
              <Link href={`/competitors/${s.b_id}`} className="font-medium hover:underline">
                {s.b_name}
              </Link>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="secondary" onClick={() => setPending({ target: { id: s.a_id, name: s.a_name }, source: { id: s.b_id, name: s.b_name } })}>
                Keep first
              </Button>
              <Button size="sm" variant="secondary" onClick={() => setPending({ target: { id: s.b_id, name: s.b_name }, source: { id: s.a_id, name: s.a_name } })}>
                Keep second
              </Button>
            </div>
          </Card>
        ))}
      </ul>
      <Confirm
        open={!!pending}
        onOpenChange={(o) => !o && setPending(null)}
        title="Merge these bidders?"
        description={pending ? `All results of “${pending.source.name}” move to “${pending.target.name}”, and the old name becomes an alias. This can't be undone.` : ""}
        confirmLabel="Merge"
        loading={m.isPending}
        onConfirm={() => pending && m.mutate(pending)}
      />
    </>
  );
}

function CompetitorsInner() {
  const { can } = useAuth();
  const [f, set] = useQueryStates(
    { q: parseAsString.withDefault(""), sort: parseAsString.withDefault("wins"), page: parseAsInteger.withDefault(1), tab: parseAsString.withDefault("list") },
    { history: "replace" },
  );
  const [includeUs, setIncludeUs] = useState(false);
  const [q, setQ] = useState(f.q);
  const [selected, setSelected] = useState<string[]>([]);
  useEffect(() => {
    const id = setTimeout(() => q !== f.q && set({ q, page: null }), 300);
    return () => clearTimeout(id);
  }, [q, f.q, set]);
  const query = { q: f.q, sort: f.sort, page: f.page, page_size: 50, include_us: includeUs };
  const res = useQuery({ queryKey: ["competitors", query], queryFn: () => api.get<Page<CompetitorListItem>>("/competitors", query), placeholderData: (p) => p });
  const pages = res.data ? Math.max(1, Math.ceil(res.data.total / res.data.page_size)) : 1;
  const canMerge = can("admin", "manager");

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="Competitors"
        description="Everyone who bid against us in published results — names are normalised and fuzzy-matched."
        actions={
          <Button asChild variant={selected.length >= 2 ? "primary" : "secondary"}>
            <Link href={`/competitors/compare${selected.length ? `?ids=${selected.join(",")}` : ""}`}>
              <Scale /> Compare{selected.length ? ` (${selected.length})` : ""}
            </Link>
          </Button>
        }
      />
      <Tabs value={f.tab} onValueChange={(v) => set({ tab: v === "list" ? null : v })}>
        <TabsList aria-label="Competitor sections">
          <TabsTrigger value="list">All bidders{res.data ? ` (${num(res.data.total)})` : ""}</TabsTrigger>
          {canMerge && <TabsTrigger value="merge">Merge suggestions</TabsTrigger>}
        </TabsList>
        <TabsContent value="list" className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center gap-3">
            <div className="relative w-full max-w-sm">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
              <Input data-page-search className="pl-8" placeholder="Search name or alias" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search competitors" />
            </div>
            <label className="flex items-center gap-2 text-sm">
              <Switch checked={includeUs} onCheckedChange={setIncludeUs} aria-label="Include Enertech" /> Include Enertech
            </label>
            {selected.length > 0 && (
              <span className="text-sm text-muted-foreground">
                {selected.length} selected for comparison (max 3){" "}
                <Button variant="link" size="sm" onClick={() => setSelected([])}>
                  Clear
                </Button>
              </span>
            )}
          </div>
          {res.isError ? (
            <ErrorState error={res.error} onRetry={() => res.refetch()} />
          ) : !res.data ? (
            <TableSkeleton rows={10} cols={7} />
          ) : res.data.items.length === 0 ? (
            <EmptyState icon={<Users className="size-6" />} title="No competitors found" description="Competitors appear once bid results are captured." />
          ) : (
            <Card className={cn("overflow-x-auto", res.isFetching && "opacity-70")}>
              <table className="w-full min-w-[860px] text-sm">
                <caption className="sr-only">Competitors</caption>
                <thead className="bg-muted text-xs text-muted-foreground">
                  <tr>
                    <th scope="col" className="w-10 px-3 py-2">
                      <span className="sr-only">Select to compare</span>
                    </th>
                    {COLS.map((c) => (
                      <th key={c.label} scope="col" className={cn("px-3 py-2 font-medium", c.numeric ? "text-right" : "text-left")} aria-sort={c.key && f.sort === c.key ? (c.key === "name" ? "ascending" : "descending") : undefined}>
                        {c.key ? (
                          <button type="button" className={cn("hover:text-foreground", f.sort === c.key && "font-semibold text-foreground")} onClick={() => set({ sort: c.key, page: null })}>
                            {c.label}
                            {f.sort === c.key && " ↓"}
                          </button>
                        ) : (
                          c.label
                        )}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {res.data.items.map((c) => {
                    const sel = selected.includes(c.id);
                    return (
                      <tr key={c.id} className={cn("border-t border-border hover:bg-muted/50", c.is_us && "bg-primary-soft/40")}>
                        <td className="px-3 py-2.5">
                          <Checkbox
                            checked={sel}
                            disabled={!sel && selected.length >= 3}
                            onCheckedChange={(v) => setSelected(v ? [...selected, c.id] : selected.filter((x) => x !== c.id))}
                            aria-label={`Compare ${c.name}`}
                          />
                        </td>
                        <td className="px-3 py-2.5">
                          <Link href={`/competitors/${c.id}`} className="font-medium hover:text-primary-text hover:underline">
                            {c.name}
                          </Link>
                          {c.is_us && <Badge tone="primary" className="ml-2">Us</Badge>}
                          {c.watched && <Badge tone="info" className="ml-2">Watched</Badge>}
                          <DemoBadge show={c.is_demo} />
                          {c.aliases.length > 0 && <p className="truncate text-xs text-muted-foreground">aka {c.aliases.slice(0, 2).join(", ")}</p>}
                          {c.state && <p className="text-xs text-muted-foreground">{c.state}</p>}
                        </td>
                        <td className="num px-3 py-2.5 text-right">{num(c.participated)}</td>
                        <td className="num px-3 py-2.5 text-right">{num(c.wins)}</td>
                        <td className="num px-3 py-2.5 text-right">{pct(c.win_rate)}</td>
                        <td className="num px-3 py-2.5 text-right">{c.avg_discount_pct === null ? "—" : `${c.avg_discount_pct.toFixed(1)}%`}</td>
                        <td className="num px-3 py-2.5 text-right">{c.states_active}</td>
                        <td className="px-3 py-2.5 whitespace-nowrap">{dateOnly(c.last_seen)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <div className="flex items-center justify-end gap-2 border-t border-border px-4 py-2">
                <Button variant="secondary" size="sm" disabled={f.page <= 1} onClick={() => set({ page: f.page - 1 })}>
                  Previous
                </Button>
                <span className="text-xs text-muted-foreground">
                  Page {f.page} of {pages}
                </span>
                <Button variant="secondary" size="sm" disabled={f.page >= pages} onClick={() => set({ page: f.page + 1 })}>
                  Next
                </Button>
              </div>
            </Card>
          )}
        </TabsContent>
        {canMerge && (
          <TabsContent value="merge">
            <MergeSuggestions />
          </TabsContent>
        )}
      </Tabs>
    </div>
  );
}

export default function CompetitorsPage() {
  return (
    <Suspense>
      <CompetitorsInner />
    </Suspense>
  );
}
