"use client";

import type { CompareOut } from "@tenderpulse/api-client";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Plus, Scale, Trophy, X } from "lucide-react";
import Link from "next/link";
import { parseAsArrayOf, parseAsFloat, parseAsString, useQueryStates } from "nuqs";
import { Suspense } from "react";
import { BarsChart, ChartCard, Legend, useChartColors } from "@/components/charts/chart";
import { CompetitorPicker } from "@/components/competitors/picker";
import { RankMedal } from "@/components/tenders/chips";
import { Button } from "@/components/ui/button";
import { Input, NativeSelect } from "@/components/ui/input";
import { Badge, Card, CardContent, CardHeader, CardTitle, Skeleton } from "@/components/ui/primitives";
import { EmptyState, ErrorState, PageHeader } from "@/components/ui/states";
import { api } from "@/lib/api";
import { dateOnly, inr, inrShort, num, pct } from "@/lib/format";
import { useLookups } from "@/lib/hooks";
import { cn } from "@/lib/utils";

function CompareInner() {
  const lookups = useLookups();
  const { series } = useChartColors();
  const [f, set] = useQueryStates(
    {
      ids: parseAsArrayOf(parseAsString).withDefault([]),
      state: parseAsString,
      buyer: parseAsString,
      from: parseAsString,
      to: parseAsString,
      min_value: parseAsFloat,
      max_value: parseAsFloat,
    },
    { history: "replace" },
  );
  const buyers = useQuery({ queryKey: ["results", "buyers"], queryFn: () => api.get<{ id: string; name: string }[]>("/results/buyers") });
  const q = useQuery({
    queryKey: ["competitors", "compare", f],
    queryFn: () => api.get<CompareOut>("/competitors/compare", { ...f, ids: f.ids.join(",") }),
    enabled: f.ids.length >= 2,
    placeholderData: (p) => p,
  });
  const d = q.data;
  const bidders = d?.bidders ?? [];
  const colorOf = (id: string) => series[Math.max(0, f.ids.indexOf(id))];
  const chartRows = bidders.map((b) => ({ name: b.name.length > 22 ? b.name.slice(0, 21) + "…" : b.name, participated: b.participated, won: b.won, lost: b.lost, disqualified: b.disqualified }));
  const stats: { label: string; get: (b: CompareOut["bidders"][number]) => string; best?: (b: CompareOut["bidders"][number]) => number }[] = [
    { label: "Tenders bid", get: (b) => num(b.participated), best: (b) => b.participated },
    { label: "Won", get: (b) => num(b.won), best: (b) => b.won },
    { label: "Lost", get: (b) => num(b.lost) },
    { label: "Disqualified", get: (b) => num(b.disqualified) },
    { label: "Win rate", get: (b) => pct(b.win_rate), best: (b) => b.win_rate },
    { label: "Value won", get: (b) => inrShort(b.won_value), best: (b) => b.won_value },
    { label: "Avg discount vs estimate", get: (b) => (b.avg_discount_pct == null ? "—" : `${b.avg_discount_pct.toFixed(1)}%`) },
    { label: "Average rank", get: (b) => (b.avg_rank == null ? "—" : `L${b.avg_rank.toFixed(1)}`), best: (b) => -(b.avg_rank ?? Infinity) },
    { label: "Top states", get: (b) => b.top_states.map((s) => `${s.label} (${s.value})`).join(", ") || "—" },
  ];

  return (
    <div className="flex flex-col gap-5">
      <Button asChild variant="link" size="sm" className="self-start px-0">
        <Link href="/competitors">
          <ArrowLeft /> Competitors
        </Link>
      </Button>
      <PageHeader title="Compare bidders" description="Pick 2–3 bidders (Enertech included) to compare participation, wins, prices and the tenders where they met." />

      <Card className="flex flex-wrap items-center gap-2 p-3">
        {f.ids.map((id, i) => {
          const b = bidders.find((x) => x.id === id);
          return (
            <span key={id} className="flex items-center gap-1.5 rounded-full border border-border bg-card py-1 pr-1.5 pl-2.5 text-sm">
              <span className="size-2.5 rounded-full" style={{ background: series[i] }} aria-hidden />
              {b?.name ?? "Loading…"}
              <button type="button" aria-label={`Remove ${b?.name ?? "bidder"}`} onClick={() => set({ ids: f.ids.filter((x) => x !== id) })} className="rounded-full p-0.5 hover:bg-muted">
                <X className="size-3.5" />
              </button>
            </span>
          );
        })}
        {f.ids.length < 3 && (
          <CompetitorPicker
            exclude={f.ids}
            onPick={(c) => set({ ids: [...f.ids, c.id] })}
            trigger={
              <Button variant="secondary" size="sm">
                <Plus /> Add bidder
              </Button>
            }
          />
        )}
        <span className="mx-1 hidden h-6 w-px bg-border sm:block" aria-hidden />
        <NativeSelect aria-label="State" value={f.state ?? ""} onChange={(e) => set({ state: e.target.value || null })} className="h-8 w-40 text-sm">
          <option value="">All states</option>
          {lookups.data?.states.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </NativeSelect>
        <NativeSelect aria-label="Buyer" value={f.buyer ?? ""} onChange={(e) => set({ buyer: e.target.value || null })} className="h-8 w-52 text-sm">
          <option value="">All buyers</option>
          {buyers.data?.map((b) => (
            <option key={b.id} value={b.id}>
              {b.name}
            </option>
          ))}
        </NativeSelect>
        <Input type="date" aria-label="From" value={f.from ?? ""} onChange={(e) => set({ from: e.target.value || null })} className="h-8 w-36 text-sm" />
        <Input type="date" aria-label="To" value={f.to ?? ""} onChange={(e) => set({ to: e.target.value || null })} className="h-8 w-36 text-sm" />
        <Input inputMode="numeric" aria-label="Min value" placeholder="Min ₹" value={f.min_value ?? ""} onChange={(e) => set({ min_value: e.target.value ? Number(e.target.value.replace(/\D/g, "")) : null })} className="h-8 w-28 text-sm" />
        <Input inputMode="numeric" aria-label="Max value" placeholder="Max ₹" value={f.max_value ?? ""} onChange={(e) => set({ max_value: e.target.value ? Number(e.target.value.replace(/\D/g, "")) : null })} className="h-8 w-28 text-sm" />
      </Card>

      {f.ids.length < 2 ? (
        <EmptyState icon={<Scale className="size-6" />} title="Pick at least two bidders" description="Add bidders above, or tick up to three rows on the Competitors list and press Compare." />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !d ? (
        <Skeleton className="h-96" />
      ) : (
        <>
          <Card className={cn("overflow-x-auto", q.isFetching && "opacity-70")}>
            <table className="w-full text-sm">
              <caption className="sr-only">Bidder comparison</caption>
              <thead>
                <tr className="border-b border-border">
                  <th scope="col" className="w-48 px-4 py-3 text-left text-xs font-medium text-muted-foreground">Metric</th>
                  {bidders.map((b) => (
                    <th key={b.id} scope="col" className="px-4 py-3 text-left">
                      <span className="flex items-center gap-2">
                        <span className="size-2.5 shrink-0 rounded-full" style={{ background: colorOf(b.id) }} aria-hidden />
                        <Link href={`/competitors/${b.id}`} className="font-semibold hover:underline">
                          {b.name}
                        </Link>
                        {b.is_us && <Badge tone="primary">Us</Badge>}
                      </span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {stats.map((s) => {
                  const bestVal = s.best ? Math.max(...bidders.map(s.best)) : null;
                  return (
                    <tr key={s.label} className="border-t border-border">
                      <th scope="row" className="px-4 py-2.5 text-left font-normal text-muted-foreground">
                        {s.label}
                      </th>
                      {bidders.map((b) => {
                        const isBest = s.best && bidders.length > 1 && s.best(b) === bestVal && Number.isFinite(bestVal);
                        return (
                          <td key={b.id} className={cn("px-4 py-2.5", s.label !== "Top states" && "num", isBest && "font-semibold text-success-text")}>
                            {s.get(b)}
                            {isBest && <Trophy className="ml-1 inline size-3.5" aria-label="best" />}
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </Card>

          <ChartCard
            title="Participation and outcomes"
            description="Tenders bid, won, lost and disqualified in the selected period"
            legend={
              <Legend
                series={[
                  { key: "participated", label: "Bid" },
                  { key: "won", label: "Won" },
                  { key: "lost", label: "Lost" },
                  { key: "disqualified", label: "Disqualified" },
                ]}
                colors={series}
              />
            }
            table={{
              columns: [
                { key: "name", label: "Bidder" },
                { key: "participated", label: "Bid", numeric: true },
                { key: "won", label: "Won", numeric: true },
                { key: "lost", label: "Lost", numeric: true },
                { key: "disqualified", label: "Disqualified", numeric: true },
              ],
              rows: chartRows,
            }}
          >
            <BarsChart
              data={chartRows}
              xKey="name"
              series={[
                { key: "participated", label: "Bid" },
                { key: "won", label: "Won" },
                { key: "lost", label: "Lost" },
                { key: "disqualified", label: "Disqualified" },
              ]}
            />
          </ChartCard>

          <Card>
            <CardHeader>
              <CardTitle>
                Tenders where they met <span className="num font-normal text-muted-foreground">({num(d.common_count)})</span>
              </CardTitle>
            </CardHeader>
            {d.common.length === 0 ? (
              <CardContent>
                <p className="text-sm text-muted-foreground">These bidders never bid on the same tender in this period.</p>
              </CardContent>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[720px] text-sm">
                  <caption className="sr-only">Common tenders</caption>
                  <thead className="bg-muted text-xs text-muted-foreground">
                    <tr>
                      <th scope="col" className="px-4 py-2 text-left font-medium">Tender</th>
                      <th scope="col" className="px-4 py-2 text-right font-medium">Value</th>
                      {bidders.map((b) => (
                        <th key={b.id} scope="col" className="px-4 py-2 text-left font-medium">
                          <span className="flex items-center gap-1.5">
                            <span className="size-2 rounded-full" style={{ background: colorOf(b.id) }} aria-hidden />
                            <span className="max-w-32 truncate">{b.name}</span>
                          </span>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {d.common.map((t) => (
                      <tr key={t.tender_id} className="border-t border-border align-top">
                        <td className="max-w-md px-4 py-2.5">
                          <Link href={`/tenders/${t.tender_id}?tab=results`} className="line-clamp-2 font-medium hover:underline">
                            {t.tender_title}
                          </Link>
                          <span className="text-xs text-muted-foreground">
                            {t.buyer} · {dateOnly(t.date)}
                          </span>
                        </td>
                        <td className="num px-4 py-2.5 text-right">{inrShort(t.tender_value)}</td>
                        {bidders.map((b) => {
                          const e = t.entries.find((x) => x.bidder_id === b.id);
                          return (
                            <td key={b.id} className="px-4 py-2.5">
                              {e ? (
                                <span className="flex flex-col">
                                  <span className="flex items-center gap-1">
                                    <RankMedal rank={e.rank} />
                                    {e.is_winner && <Trophy className="size-3.5 text-success-text" aria-label="winner" />}
                                    {e.technical_status === "disqualified" && <Badge tone="danger">DQ</Badge>}
                                  </span>
                                  <span className="num text-xs text-muted-foreground">{inr(e.quoted_price)}</span>
                                </span>
                              ) : (
                                <span className="text-muted-foreground">—</span>
                              )}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      )}
    </div>
  );
}

export default function ComparePage() {
  return (
    <Suspense>
      <CompareInner />
    </Suspense>
  );
}
