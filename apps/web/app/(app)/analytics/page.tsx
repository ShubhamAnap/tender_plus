"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { parseAsString, useQueryStates } from "nuqs";
import { Suspense } from "react";
import { BarsChart, ChartCard, HBarsChart, Legend, LinesChart, periodLabel, useChartColors } from "@/components/charts/chart";
import { Input, NativeSelect } from "@/components/ui/input";
import { Card, CardContent, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/primitives";
import { ErrorState, PageHeader } from "@/components/ui/states";
import { api } from "@/lib/api";
import { FAMILY_LABELS, inr, inrShort, num, pct } from "@/lib/format";
import { useLookups } from "@/lib/hooks";

type Market = {
  families: string[];
  volume: Record<string, string | number>[];
  value: Record<string, string | number>[];
  by_state: { state: string; count: number; value: number }[];
  by_category: { category: string; count: number; value: number }[];
  by_tag: { tag: string; count: number }[];
};
type Prices = {
  items: { item: string; tenders: number }[];
  item: string | null;
  series: { period: string; min: number; median: number; max: number; bids: number }[];
  l1_points: { date: string; unit_price: number; bidder: string; tender_id: string }[];
  gap_distribution: { bucket: string; count: number }[];
  avg_l1_l2_gap_pct: number | null;
};
type Buyers = { top_buyers: { buyer_id: string; buyer: string; state: string | null; tenders: number; value: number; our_bids: number; our_wins: number; our_win_rate: number | null }[] };
type Perf = {
  stages: { stage: string; count: number }[];
  funnel: { stage: string; count: number }[];
  no_go_reasons: { reason: string; count: number }[];
  loss_reasons: { reason: string; count: number }[];
  our_rank_distribution: { rank: string; count: number }[];
  win_loss_trend: { period: string; won: number; lost: number }[];
};
type Comp = { top: { id: string; name: string; participated: number; wins: number; win_rate: number; avg_discount_pct: number | null; won_value: number }[] };

const short = (s: string, n = 26) => (s.length > n ? s.slice(0, n - 1) + "…" : s);

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <Card>
      <CardContent className="pt-4">
        <p className="text-sm text-muted-foreground">{label}</p>
        <p className="num mt-1 text-xl font-semibold">{value}</p>
        {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
      </CardContent>
    </Card>
  );
}

function MarketTab({ f, set }: { f: Record<string, string | null>; set: (v: Record<string, string | null>) => void }) {
  const lookups = useLookups();
  const { series } = useChartColors();
  const q = useQuery({ queryKey: ["analytics", "market", f], queryFn: () => api.get<Market>("/analytics/market", { from: f.from, to: f.to, state: f.state, portal: f.portal, category: f.category }), placeholderData: (p) => p });
  const comp = useQuery({ queryKey: ["analytics", "competitors"], queryFn: () => api.get<Comp>("/analytics/competitors") });
  const d = q.data;
  const fam = (d?.families ?? []).map((k) => ({ key: k, label: FAMILY_LABELS[k] ?? k }));
  const fill = (rows: Record<string, string | number>[]) => rows.map((r) => Object.fromEntries([["period", r.period], ...fam.map((x) => [x.key, Number(r[x.key] ?? 0)])]));
  const totals = d ? { count: d.by_category.reduce((s, x) => s + x.count, 0), value: d.by_category.reduce((s, x) => s + x.value, 0) } : null;
  return (
    <div className="flex flex-col gap-5">
      <Card className="flex flex-wrap items-center gap-2 p-3">
        <Input type="date" aria-label="From" value={f.from ?? ""} onChange={(e) => set({ from: e.target.value || null })} className="h-8 w-36 text-sm" />
        <span className="text-muted-foreground">–</span>
        <Input type="date" aria-label="To" value={f.to ?? ""} onChange={(e) => set({ to: e.target.value || null })} className="h-8 w-36 text-sm" />
        <NativeSelect aria-label="State" value={f.state ?? ""} onChange={(e) => set({ state: e.target.value || null })} className="h-8 w-44 text-sm">
          <option value="">All states</option>
          {lookups.data?.states.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </NativeSelect>
        <NativeSelect aria-label="Portal" value={f.portal ?? ""} onChange={(e) => set({ portal: e.target.value || null })} className="h-8 w-52 text-sm">
          <option value="">All portals</option>
          {lookups.data?.portals.map((p) => (
            <option key={String(p.code)} value={String(p.code)}>
              {String(p.name)}
            </option>
          ))}
        </NativeSelect>
        <NativeSelect aria-label="Category" value={f.category ?? ""} onChange={(e) => set({ category: e.target.value || null })} className="h-8 w-36 text-sm">
          <option value="">All categories</option>
          {lookups.data?.categories.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </NativeSelect>
      </Card>
      {q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !d ? (
        <Skeleton className="h-96" />
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-3">
            <Stat label="Tenders" value={num(totals!.count)} hint="In the selected period" />
            <Stat label="Total estimated value" value={inrShort(totals!.value)} />
            <Stat label="Average tender value" value={inrShort(totals!.count ? totals!.value / totals!.count : null)} />
          </div>
          <div className="grid gap-6 xl:grid-cols-2">
            <ChartCard
              title="Tender volume by portal type"
              description="New tenders per month"
              legend={<Legend series={fam} colors={series} />}
              table={{ columns: [{ key: "period", label: "Month", format: (v) => periodLabel(String(v)) }, ...fam.map((x) => ({ key: x.key, label: x.label, numeric: true }))], rows: fill(d.volume) }}
            >
              <BarsChart data={fill(d.volume)} xKey="period" xFormat={periodLabel} series={fam} stacked />
            </ChartCard>
            <ChartCard
              title="Tender value by portal type"
              description="Estimated value per month"
              legend={<Legend series={fam} colors={series} />}
              table={{
                columns: [{ key: "period", label: "Month", format: (v) => periodLabel(String(v)) }, ...fam.map((x) => ({ key: x.key, label: x.label, numeric: true, format: (v: unknown) => inrShort(Number(v)) }))],
                rows: fill(d.value),
              }}
            >
              <BarsChart data={fill(d.value)} xKey="period" xFormat={periodLabel} series={fam} stacked format={inrShort} />
            </ChartCard>
            <ChartCard
              title="Value by state"
              table={{
                columns: [
                  { key: "state", label: "State" },
                  { key: "count", label: "Tenders", numeric: true },
                  { key: "value", label: "Value", numeric: true, format: (v) => inrShort(Number(v)) },
                ],
                rows: d.by_state,
              }}
            >
              <HBarsChart data={d.by_state} labelKey="state" valueKey="value" valueLabel="Value" format={inrShort} />
            </ChartCard>
            <ChartCard
              title="Tenders by product tag"
              description="A tender can carry several tags"
              table={{ columns: [{ key: "tag", label: "Tag" }, { key: "count", label: "Tenders", numeric: true }], rows: d.by_tag }}
              height={Math.max(240, d.by_tag.length * 24)}
            >
              <HBarsChart data={d.by_tag} labelKey="tag" valueKey="count" valueLabel="Tenders" />
            </ChartCard>
          </div>
          {comp.data && (
            <Card className="overflow-x-auto">
              <div className="px-5 pt-4 pb-2">
                <h2 className="text-base font-semibold">Most active competitors</h2>
              </div>
              <table className="w-full text-sm">
                <caption className="sr-only">Most active competitors</caption>
                <thead className="bg-muted text-xs text-muted-foreground">
                  <tr>
                    <th scope="col" className="px-4 py-2 text-left font-medium">Bidder</th>
                    <th scope="col" className="px-4 py-2 text-right font-medium">Bids</th>
                    <th scope="col" className="px-4 py-2 text-right font-medium">Wins</th>
                    <th scope="col" className="px-4 py-2 text-right font-medium">Win rate</th>
                    <th scope="col" className="px-4 py-2 text-right font-medium">Avg discount</th>
                    <th scope="col" className="px-4 py-2 text-right font-medium">Value won</th>
                  </tr>
                </thead>
                <tbody>
                  {comp.data.top.map((c) => (
                    <tr key={c.id} className="border-t border-border">
                      <td className="px-4 py-2">
                        <Link href={`/competitors/${c.id}`} className="font-medium hover:underline">
                          {c.name}
                        </Link>
                      </td>
                      <td className="num px-4 py-2 text-right">{c.participated}</td>
                      <td className="num px-4 py-2 text-right">{c.wins}</td>
                      <td className="num px-4 py-2 text-right">{pct(c.win_rate)}</td>
                      <td className="num px-4 py-2 text-right">{c.avg_discount_pct == null ? "—" : `${c.avg_discount_pct.toFixed(1)}%`}</td>
                      <td className="num px-4 py-2 text-right">{inrShort(c.won_value)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          )}
        </>
      )}
    </div>
  );
}

function PricingTab({ item, setItem }: { item: string | null; setItem: (v: string | null) => void }) {
  const { series } = useChartColors();
  const q = useQuery({ queryKey: ["analytics", "prices", item], queryFn: () => api.get<Prices>("/analytics/prices", { item }), placeholderData: (p) => p });
  const d = q.data;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (!d) return <Skeleton className="h-96" />;
  const band = [
    { key: "min", label: "Lowest (L1)" },
    { key: "median", label: "Median" },
    { key: "max", label: "Highest" },
  ];
  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center gap-3">
        <NativeSelect aria-label="Item" value={d.item ?? ""} onChange={(e) => setItem(e.target.value || null)} className="w-96">
          {d.items.map((i) => (
            <option key={i.item} value={i.item}>
              {i.item} ({i.tenders} tenders)
            </option>
          ))}
        </NativeSelect>
        <p className="text-sm text-muted-foreground">Unit prices from bid results (quoted price ÷ BOQ quantity).</p>
      </div>
      <div className="grid gap-4 sm:grid-cols-3">
        <Stat label="Average L1–L2 gap" value={d.avg_l1_l2_gap_pct == null ? "—" : `${d.avg_l1_l2_gap_pct.toFixed(1)}%`} hint="How much L2 lost by, on average" />
        <Stat label="L1 prices recorded" value={num(d.l1_points.length)} />
        <Stat label="Latest median unit price" value={inr(d.series.at(-1)?.median ?? null)} hint={d.series.at(-1) ? periodLabel(d.series.at(-1)!.period) : undefined} />
      </div>
      <div className="grid gap-6 xl:grid-cols-2">
        <ChartCard
          title={`Unit price band — ${short(d.item ?? "", 40)}`}
          description="Lowest, median and highest quoted unit price per month"
          legend={<Legend series={band} colors={series} />}
          table={{
            columns: [
              { key: "period", label: "Month", format: (v) => periodLabel(String(v)) },
              { key: "min", label: "Lowest", numeric: true, format: (v) => inr(Number(v)) },
              { key: "median", label: "Median", numeric: true, format: (v) => inr(Number(v)) },
              { key: "max", label: "Highest", numeric: true, format: (v) => inr(Number(v)) },
              { key: "bids", label: "Bids", numeric: true },
            ],
            rows: d.series,
          }}
        >
          <LinesChart data={d.series} xKey="period" xFormat={periodLabel} series={band} format={inrShort} />
        </ChartCard>
        <ChartCard
          title="L1–L2 price gap distribution"
          description="How close the runner-up was, across all results"
          table={{ columns: [{ key: "bucket", label: "Gap" }, { key: "count", label: "Tenders", numeric: true }], rows: d.gap_distribution }}
        >
          <BarsChart data={d.gap_distribution} xKey="bucket" series={[{ key: "count", label: "Tenders" }]} single />
        </ChartCard>
      </div>
      <Card className="overflow-x-auto">
        <div className="px-5 pt-4 pb-2">
          <h2 className="text-base font-semibold">Recent L1 prices</h2>
        </div>
        <table className="w-full text-sm">
          <caption className="sr-only">Recent L1 unit prices</caption>
          <thead className="bg-muted text-xs text-muted-foreground">
            <tr>
              <th scope="col" className="px-4 py-2 text-left font-medium">Date</th>
              <th scope="col" className="px-4 py-2 text-left font-medium">L1 bidder</th>
              <th scope="col" className="px-4 py-2 text-right font-medium">Unit price</th>
            </tr>
          </thead>
          <tbody>
            {[...d.l1_points]
              .reverse()
              .slice(0, 15)
              .map((p, i) => (
                <tr key={i} className="border-t border-border">
                  <td className="px-4 py-2">
                    <Link href={`/tenders/${p.tender_id}?tab=results`} className="hover:underline">
                      {p.date.slice(0, 10)}
                    </Link>
                  </td>
                  <td className="px-4 py-2">{p.bidder}</td>
                  <td className="num px-4 py-2 text-right">{inr(p.unit_price)}</td>
                </tr>
              ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
}

function BuyersTab() {
  const q = useQuery({ queryKey: ["analytics", "buyers"], queryFn: () => api.get<Buyers>("/analytics/buyers") });
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (!q.data) return <Skeleton className="h-96" />;
  const rows = q.data.top_buyers;
  const chart = rows.slice(0, 12).map((b) => ({ ...b, label: short(b.buyer) }));
  return (
    <div className="flex flex-col gap-5">
      <ChartCard
        title="Top buyers by tender value"
        table={{
          columns: [
            { key: "buyer", label: "Buyer" },
            { key: "tenders", label: "Tenders", numeric: true },
            { key: "value", label: "Value", numeric: true, format: (v) => inrShort(Number(v)) },
          ],
          rows,
        }}
        height={Math.max(260, chart.length * 28)}
      >
        <HBarsChart data={chart} labelKey="label" valueKey="value" valueLabel="Tender value" format={inrShort} />
      </ChartCard>
      <Card className="overflow-x-auto">
        <table className="w-full text-sm">
          <caption className="sr-only">Buyers and our win rate</caption>
          <thead className="bg-muted text-xs text-muted-foreground">
            <tr>
              <th scope="col" className="px-4 py-2 text-left font-medium">Buyer</th>
              <th scope="col" className="px-4 py-2 text-right font-medium">Tenders</th>
              <th scope="col" className="px-4 py-2 text-right font-medium">Value</th>
              <th scope="col" className="px-4 py-2 text-right font-medium">Our bids</th>
              <th scope="col" className="px-4 py-2 text-right font-medium">Our wins</th>
              <th scope="col" className="px-4 py-2 text-left font-medium">Our win rate</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((b) => (
              <tr key={b.buyer_id} className="border-t border-border">
                <td className="px-4 py-2">
                  <Link href={`/tenders?tab=all&buyer=${b.buyer_id}`} className="font-medium hover:underline">
                    {b.buyer}
                  </Link>
                  {b.state && <span className="text-xs text-muted-foreground"> · {b.state}</span>}
                </td>
                <td className="num px-4 py-2 text-right">{b.tenders}</td>
                <td className="num px-4 py-2 text-right">{inrShort(b.value)}</td>
                <td className="num px-4 py-2 text-right">{b.our_bids}</td>
                <td className="num px-4 py-2 text-right">{b.our_wins}</td>
                <td className="px-4 py-2">
                  {b.our_win_rate == null ? (
                    <span className="text-muted-foreground">—</span>
                  ) : (
                    <span className="flex items-center gap-2">
                      <span className="h-1.5 w-20 overflow-hidden rounded-full bg-muted" aria-hidden>
                        <span className="block h-full rounded-full bg-primary" style={{ width: `${b.our_win_rate * 100}%` }} />
                      </span>
                      <span className="num">{pct(b.our_win_rate)}</span>
                    </span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
}

function PerformanceTab() {
  const { series } = useChartColors();
  const q = useQuery({ queryKey: ["analytics", "performance"], queryFn: () => api.get<Perf>("/analytics/performance") });
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const d = q.data;
  if (!d) return <Skeleton className="h-96" />;
  const reasons = (rows: { reason: string; count: number }[], title: string) => (
    <ChartCard title={title} table={{ columns: [{ key: "reason", label: "Reason" }, { key: "count", label: "Bids", numeric: true }], rows }} height={Math.max(140, rows.length * 34)}>
      <HBarsChart data={rows.map((r) => ({ ...r, reason: short(r.reason, 30) }))} labelKey="reason" valueKey="count" valueLabel="Bids" />
    </ChartCard>
  );
  return (
    <div className="grid gap-6 xl:grid-cols-2">
      <ChartCard title="Bid funnel" description="Identified → bid → won" table={{ columns: [{ key: "stage", label: "Stage" }, { key: "count", label: "Bids", numeric: true }], rows: d.funnel }}>
        <BarsChart data={d.funnel} xKey="stage" series={[{ key: "count", label: "Bids" }]} single />
      </ChartCard>
      <ChartCard
        title="Wins and losses"
        description="By month of result"
        legend={<Legend series={[{ key: "won", label: "Won" }, { key: "lost", label: "Lost" }]} colors={series} />}
        table={{
          columns: [
            { key: "period", label: "Month", format: (v) => periodLabel(String(v)) },
            { key: "won", label: "Won", numeric: true },
            { key: "lost", label: "Lost", numeric: true },
          ],
          rows: d.win_loss_trend,
        }}
      >
        <LinesChart data={d.win_loss_trend} xKey="period" xFormat={periodLabel} series={[{ key: "won", label: "Won" }, { key: "lost", label: "Lost" }]} />
      </ChartCard>
      <ChartCard title="Where we ranked" description="Our rank in published results" table={{ columns: [{ key: "rank", label: "Rank" }, { key: "count", label: "Tenders", numeric: true }], rows: d.our_rank_distribution }}>
        <BarsChart data={d.our_rank_distribution} xKey="rank" series={[{ key: "count", label: "Tenders" }]} single />
      </ChartCard>
      <ChartCard title="Bids by current stage" table={{ columns: [{ key: "stage", label: "Stage" }, { key: "count", label: "Bids", numeric: true }], rows: d.stages }}>
        <BarsChart data={d.stages} xKey="stage" series={[{ key: "count", label: "Bids" }]} single />
      </ChartCard>
      {reasons(d.no_go_reasons, "Reasons for no-go")}
      {reasons(d.loss_reasons, "Reasons for losing")}
    </div>
  );
}

function AnalyticsInner() {
  const [f, set] = useQueryStates(
    { tab: parseAsString.withDefault("market"), from: parseAsString, to: parseAsString, state: parseAsString, portal: parseAsString, category: parseAsString, item: parseAsString },
    { history: "replace" },
  );
  return (
    <div className="flex flex-col gap-5">
      <PageHeader title="Analytics" description="Market trends, prices, buyers and our own performance. Every chart has a table view and PNG/Excel download." />
      <Tabs value={f.tab} onValueChange={(v) => set({ tab: v === "market" ? null : v })}>
        <TabsList aria-label="Analytics sections">
          <TabsTrigger value="market">Market</TabsTrigger>
          <TabsTrigger value="pricing">Pricing</TabsTrigger>
          <TabsTrigger value="buyers">Buyers</TabsTrigger>
          <TabsTrigger value="performance">Our performance</TabsTrigger>
        </TabsList>
        <TabsContent value="market">
          <MarketTab f={f} set={set} />
        </TabsContent>
        <TabsContent value="pricing">
          <PricingTab item={f.item} setItem={(v) => set({ item: v })} />
        </TabsContent>
        <TabsContent value="buyers">
          <BuyersTab />
        </TabsContent>
        <TabsContent value="performance">
          <PerformanceTab />
        </TabsContent>
      </Tabs>
    </div>
  );
}

export default function AnalyticsPage() {
  return (
    <Suspense>
      <AnalyticsInner />
    </Suspense>
  );
}
