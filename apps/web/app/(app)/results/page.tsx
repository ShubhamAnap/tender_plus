"use client";

import type { Page, ResultSummary } from "@tenderpulse/api-client";
import { useQuery } from "@tanstack/react-query";
import { Download, Search, SlidersHorizontal, Trophy, UserRound, X } from "lucide-react";
import Link from "next/link";
import { parseAsFloat, parseAsInteger, parseAsString, useQueryStates } from "nuqs";
import { Suspense, useEffect, useState } from "react";
import { toast } from "sonner";
import { CompetitorPicker } from "@/components/competitors/picker";
import { DemoBadge, RankMedal } from "@/components/tenders/chips";
import { Button } from "@/components/ui/button";
import { Input, NativeSelect } from "@/components/ui/input";
import { Badge, Card } from "@/components/ui/primitives";
import { EmptyState, ErrorState, PageHeader, TableSkeleton } from "@/components/ui/states";
import { api, download } from "@/lib/api";
import { dateOnly, inrShort, num } from "@/lib/format";
import { errMsg, useLookups } from "@/lib/hooks";
import { cn } from "@/lib/utils";

const parsers = {
  q: parseAsString.withDefault(""),
  bidder: parseAsString,
  bidder_name: parseAsString,
  buyer: parseAsString,
  state: parseAsString,
  category: parseAsString,
  outcome: parseAsString,
  from: parseAsString,
  to: parseAsString,
  min_value: parseAsFloat,
  max_value: parseAsFloat,
  sort: parseAsString.withDefault("date"),
  page: parseAsInteger.withDefault(1),
};

function ResultsInner() {
  const [f, set] = useQueryStates(parsers, { history: "replace" });
  const lookups = useLookups();
  const buyers = useQuery({ queryKey: ["results", "buyers"], queryFn: () => api.get<{ id: string; name: string }[]>("/results/buyers") });
  const [q, setQ] = useState(f.q);
  const [exporting, setExporting] = useState(false);
  const [showFilters, setShowFilters] = useState(false);
  useEffect(() => {
    const id = setTimeout(() => q !== f.q && set({ q, page: null }), 350);
    return () => clearTimeout(id);
  }, [q, f.q, set]);

  const { bidder_name: _bn, page, ...rest } = f;
  const query = { ...rest, page, page_size: 50 };
  const res = useQuery({ queryKey: ["results", query], queryFn: () => api.get<Page<ResultSummary>>("/results", query), placeholderData: (p) => p });
  const pages = res.data ? Math.max(1, Math.ceil(res.data.total / res.data.page_size)) : 1;
  const anyFilter = !!(f.q || f.bidder || f.buyer || f.state || f.category || f.outcome || f.from || f.to || f.min_value || f.max_value);

  async function exportX() {
    setExporting(true);
    try {
      const { page: _p, ...q2 } = rest as typeof rest & { page?: number };
      const name = await download("/results/export.xlsx", q2);
      toast.success("Results exported", { description: name });
    } catch (e) {
      toast.error(errMsg(e));
    } finally {
      setExporting(false);
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="Results"
        description="Historical bid results — L1/L2 prices, our rank and the winner for every tender with published results."
        actions={
          <Button variant="primary" onClick={exportX} loading={exporting}>
            <Download /> Export Excel
          </Button>
        }
      />
      <Card className="flex flex-wrap items-end gap-3 p-3">
        <div className="relative min-w-56 flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
          <Input data-page-search className="pl-8" placeholder="Search tender title, ref no, item…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search results" />
        </div>
        <Button variant="secondary" className="md:hidden" aria-expanded={showFilters} onClick={() => setShowFilters((v) => !v)}>
          <SlidersHorizontal /> Filters{anyFilter ? " •" : ""}
        </Button>
        <div className={cn("flex w-full flex-wrap items-end gap-3 md:contents", !showFilters && "max-md:hidden")}>
        {f.bidder ? (
          <Badge tone="primary" className="h-9 gap-1.5 px-3 text-sm">
            <UserRound className="size-3.5" /> {f.bidder_name ?? "Bidder"}
            <button type="button" aria-label="Clear bidder filter" onClick={() => set({ bidder: null, bidder_name: null, page: null })}>
              <X className="size-3.5" />
            </button>
          </Badge>
        ) : (
          <CompetitorPicker
            onPick={(c) => set({ bidder: c.id, bidder_name: c.name, page: null })}
            trigger={
              <Button variant="secondary">
                <UserRound /> Bidder
              </Button>
            }
          />
        )}
        <NativeSelect aria-label="Buyer" value={f.buyer ?? ""} onChange={(e) => set({ buyer: e.target.value || null, page: null })} className="w-56">
          <option value="">All buyers</option>
          {buyers.data?.map((b) => (
            <option key={b.id} value={b.id}>
              {b.name}
            </option>
          ))}
        </NativeSelect>
        <NativeSelect aria-label="State" value={f.state ?? ""} onChange={(e) => set({ state: e.target.value || null, page: null })} className="w-44">
          <option value="">All states</option>
          {lookups.data?.states.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </NativeSelect>
        <NativeSelect aria-label="Category" value={f.category ?? ""} onChange={(e) => set({ category: e.target.value || null, page: null })} className="w-44">
          <option value="">All categories</option>
          {lookups.data?.categories.map((s) => (
            <option key={s} value={s} className="capitalize">
              {s}
            </option>
          ))}
        </NativeSelect>
        <NativeSelect
          aria-label={f.bidder ? "Outcome for selected bidder" : "Outcome for Enertech"}
          value={f.outcome ?? ""}
          onChange={(e) => set({ outcome: e.target.value || null, page: null })}
          className="w-44"
        >
          <option value="">Any outcome</option>
          <option value="won">{f.bidder ? "Bidder won" : "We won"}</option>
          <option value="lost">{f.bidder ? "Bidder lost" : "We lost"}</option>
          <option value="disqualified">Disqualified</option>
        </NativeSelect>
        <div className="flex items-center gap-1">
          <Input type="date" aria-label="From date" value={f.from ?? ""} onChange={(e) => set({ from: e.target.value || null, page: null })} className="w-36" />
          <span className="text-muted-foreground">–</span>
          <Input type="date" aria-label="To date" value={f.to ?? ""} onChange={(e) => set({ to: e.target.value || null, page: null })} className="w-36" />
        </div>
        <div className="flex items-center gap-1">
          <Input inputMode="numeric" aria-label="Min tender value" placeholder="Min ₹" value={f.min_value ?? ""} onChange={(e) => set({ min_value: e.target.value ? Number(e.target.value.replace(/\D/g, "")) : null, page: null })} className="w-28" />
          <span className="text-muted-foreground">–</span>
          <Input inputMode="numeric" aria-label="Max tender value" placeholder="Max ₹" value={f.max_value ?? ""} onChange={(e) => set({ max_value: e.target.value ? Number(e.target.value.replace(/\D/g, "")) : null, page: null })} className="w-28" />
        </div>
        <NativeSelect aria-label="Sort" value={f.sort} onChange={(e) => set({ sort: e.target.value })} className="w-40">
          <option value="date">Newest result</option>
          <option value="-date">Oldest result</option>
          <option value="value">Highest value</option>
          <option value="bidders">Most bidders</option>
        </NativeSelect>
        {anyFilter && (
          <Button variant="link" size="sm" onClick={() => (setQ(""), set({ q: "", bidder: null, bidder_name: null, buyer: null, state: null, category: null, outcome: null, from: null, to: null, min_value: null, max_value: null, page: null }))}>
            Clear all
          </Button>
        )}
        </div>
      </Card>

      {res.isError ? (
        <ErrorState error={res.error} onRetry={() => res.refetch()} />
      ) : !res.data ? (
        <TableSkeleton rows={10} cols={8} />
      ) : res.data.items.length === 0 ? (
        <EmptyState icon={<Trophy className="size-6" />} title="No results match" description="Try a wider date range or clear the bidder filter." />
      ) : (
        <Card className={cn("overflow-hidden", res.isFetching && "opacity-70")}>
          {/* Desktop / tablet: full table */}
          <div className="overflow-x-auto max-md:hidden">
            <table className="w-full min-w-[1040px] text-sm">
              <caption className="sr-only">Bid results, {res.data.total} rows</caption>
              <thead className="bg-muted text-xs text-muted-foreground">
                <tr>
                  <th scope="col" className="px-4 py-2 text-left font-medium">Tender</th>
                  <th scope="col" className="px-3 py-2 text-left font-medium whitespace-nowrap">Result date</th>
                  <th scope="col" className="px-3 py-2 text-right font-medium whitespace-nowrap">Tender value</th>
                  <th scope="col" className="px-3 py-2 text-left font-medium">L1 (lowest)</th>
                  <th scope="col" className="px-3 py-2 text-left font-medium">L2</th>
                  <th scope="col" className="px-3 py-2 text-left font-medium whitespace-nowrap">Our bid</th>
                  <th scope="col" className="px-3 py-2 text-right font-medium">Bidders</th>
                  <th scope="col" className="px-4 py-2 text-right font-medium">Awarded</th>
                </tr>
              </thead>
              <tbody>
                {res.data.items.map((r) => {
                  const gap = r.l1_price && r.l2_price ? ((r.l2_price - r.l1_price) / r.l1_price) * 100 : null;
                  return (
                    <tr key={r.tender_id} className="border-t border-border align-top hover:bg-muted/50">
                      <td className="max-w-72 px-4 py-2.5">
                        <Link href={`/tenders/${r.tender_id}?tab=results`} className="line-clamp-2 font-medium hover:text-primary-text hover:underline">
                          {r.tender_title}
                        </Link>
                        <p className="mt-0.5 flex min-w-0 items-center gap-1.5 text-xs text-muted-foreground">
                          <span className="truncate">{[r.buyer, r.state].filter(Boolean).join(" · ")}</span>
                          <DemoBadge show={r.is_demo} />
                        </p>
                      </td>
                      <td className="px-3 py-2.5 whitespace-nowrap">{dateOnly(r.result_date)}</td>
                      <td className="num px-3 py-2.5 text-right">{inrShort(r.tender_value)}</td>
                      <td className="max-w-48 px-3 py-2.5">
                        <BidderCell id={r.l1_bidder_id} name={r.l1_bidder} price={r.l1_price} rank={1} />
                      </td>
                      <td className="max-w-48 px-3 py-2.5">
                        <BidderCell id={r.l2_bidder_id} name={r.l2_bidder} price={r.l2_price} rank={2} extra={gap === null ? null : `+${gap.toFixed(1)}% vs L1`} />
                      </td>
                      <td className="px-3 py-2.5 whitespace-nowrap">
                        {r.our_rank ? (
                          <div className="flex flex-col gap-0.5">
                            <RankMedal rank={r.our_rank} />
                            <span className="num text-xs text-muted-foreground">{inrShort(r.our_price)}</span>
                          </div>
                        ) : (
                          <span className="text-xs text-muted-foreground">Did not bid</span>
                        )}
                      </td>
                      <td className="num px-3 py-2.5 text-right">{r.bidders_count}</td>
                      <td className="num px-4 py-2.5 text-right">{inrShort(r.awarded_value)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {/* Phone: one card per result */}
          <ul className="divide-y divide-border md:hidden">
            {res.data.items.map((r) => (
              <li key={r.tender_id} className="flex flex-col gap-2 p-3">
                <Link href={`/tenders/${r.tender_id}?tab=results`} className="line-clamp-2 font-medium hover:underline">
                  {r.tender_title}
                </Link>
                <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
                  <span className="truncate">{dateOnly(r.result_date)} · {r.buyer}</span>
                  <DemoBadge show={r.is_demo} />
                </p>
                <div className="grid grid-cols-2 gap-2 rounded-input bg-muted/60 p-2">
                  <BidderCell id={r.l1_bidder_id} name={r.l1_bidder} price={r.l1_price} rank={1} />
                  <BidderCell id={r.l2_bidder_id} name={r.l2_bidder} price={r.l2_price} rank={2} />
                </div>
                <p className="flex items-center justify-between text-xs text-muted-foreground">
                  <span>{r.bidders_count} bidders · value <span className="num">{inrShort(r.tender_value)}</span></span>
                  {r.our_rank ? (
                    <span className="flex items-center gap-1">Our rank <RankMedal rank={r.our_rank} /></span>
                  ) : (
                    <span>Did not bid</span>
                  )}
                </p>
              </li>
            ))}
          </ul>
          <div className="flex items-center justify-between border-t border-border px-4 py-2 text-sm">
            <span className="text-muted-foreground">{num(res.data.total)} results</span>
            <div className="flex items-center gap-2">
              <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => set({ page: page - 1 })}>
                Previous
              </Button>
              <span className="text-xs text-muted-foreground">
                Page {page} of {pages}
              </span>
              <Button variant="secondary" size="sm" disabled={page >= pages} onClick={() => set({ page: page + 1 })}>
                Next
              </Button>
            </div>
          </div>
        </Card>
      )}
    </div>
  );
}

function BidderCell({ id, name, price, rank, extra }: { id: string | null | undefined; name: string | null | undefined; price: number | null | undefined; rank: 1 | 2; extra?: string | null }) {
  if (!name && price == null) return <span className="text-xs text-muted-foreground">—</span>;
  return (
    <div className="flex min-w-0 flex-col gap-0.5">
      <span className="flex min-w-0 items-center gap-1.5">
        <span className={cn("shrink-0 text-xs font-semibold", rank === 1 ? "text-rank-1" : "text-rank-2")}>L{rank}</span>
        {id ? (
          <Link href={`/competitors/${id}`} className="truncate hover:underline" title={name ?? undefined}>
            {name}
          </Link>
        ) : (
          <span className="truncate" title={name ?? undefined}>{name ?? "—"}</span>
        )}
      </span>
      <span className="num text-sm font-medium">
        {inrShort(price)}
        {extra && <span className="ml-1.5 text-xs font-normal text-muted-foreground">{extra}</span>}
      </span>
    </div>
  );
}

export default function ResultsPage() {
  return (
    <Suspense>
      <ResultsInner />
    </Suspense>
  );
}
