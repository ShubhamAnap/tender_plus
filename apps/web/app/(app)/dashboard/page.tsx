"use client";

import type { TenderListItem } from "@tenderpulse/api-client";
import { useQuery } from "@tanstack/react-query";
import { AlarmClock, ArrowRight, CheckCircle2, CircleAlert, CircleDashed, IndianRupee, Inbox, Sparkles, Trophy, XCircle } from "lucide-react";
import Link from "next/link";
import { BarsChart, ChartCard, HBarsChart, Legend, LinesChart, periodLabel, useChartColors } from "@/components/charts/chart";
import { DeadlineChip, DemoBadge, Highlight, PortalChip, RelevanceBadge } from "@/components/tenders/chips";
import { QuickActions } from "@/components/tenders/actions";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle, Skeleton, Tooltip } from "@/components/ui/primitives";
import { EmptyState, ErrorState, PageHeader } from "@/components/ui/states";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { FAMILY_LABELS, inrShort, num, pct, relative } from "@/lib/format";
import { cn } from "@/lib/utils";

type Overview = {
  kpis: { new_relevant_today: number; closing_7d_tracked: number; open_value_matching: number; win_rate_12m: number | null; results_pending: number };
  closing_soon: TenderListItem[];
  new_for_you: (TenderListItem & { matched: string[] })[];
  weekly_by_portal: Record<string, string | number>[];
  value_by_state: { state: string; value: number; count: number }[];
  win_loss_trend: { period: string; won: number; lost: number }[];
  source_health: { family: string; health: string; portals: number; last_run_at: string | null }[];
};

function Kpi({ label, value, hint, icon, href }: { label: string; value: string; hint: string; icon: React.ReactNode; href: string }) {
  return (
    <Link href={href} className="group rounded-[var(--radius-card)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
      <Card className="h-full transition-colors group-hover:border-primary/40">
        <CardContent className="p-3 pt-3 md:p-4 md:pt-5">
          <div className="flex items-start justify-between gap-2">
            <p className="text-xs text-muted-foreground md:text-sm">{label}</p>
            <span className="rounded-md bg-primary-soft p-1.5 text-primary-text max-md:hidden [&_svg]:size-4" aria-hidden>
              {icon}
            </span>
          </div>
          <p className="num mt-1 text-xl font-semibold tracking-tight md:text-2xl">{value}</p>
          <p className="mt-1 text-xs text-muted-foreground max-md:line-clamp-1">{hint}</p>
        </CardContent>
      </Card>
    </Link>
  );
}

function TenderMiniRow({ t, words = [] }: { t: TenderListItem; words?: string[] }) {
  return (
    <li className="group flex items-start gap-3 px-4 py-3 hover:bg-muted/60">
      <RelevanceBadge score={t.relevance_score} aiRelevant={t.ai_relevant} aiReason={t.ai_reason} />
      <div className="min-w-0 flex-1">
        <Link href={`/tenders/${t.id}`} className="line-clamp-2 text-sm font-medium hover:text-primary-text hover:underline">
          <Highlight text={t.title} words={words} />
        </Link>
        <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
          <span className="truncate">{t.buyer?.name ?? "—"}</span>
          <span aria-hidden>·</span>
          <span className="num">{inrShort(t.tender_value)}</span>
          <PortalChip name={t.portal.name} family={t.portal.family} />
          <DemoBadge show={t.is_demo} />
        </div>
      </div>
      <div className="flex flex-col items-end gap-1">
        <DeadlineChip iso={t.bid_end_at} status={t.status} />
        <div className="opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100">
          <QuickActions t={t} />
        </div>
      </div>
    </li>
  );
}

const HEALTH = {
  ok: { icon: CheckCircle2, cls: "text-success-text", label: "Healthy" },
  degraded: { icon: CircleAlert, cls: "text-warning-text", label: "Degraded" },
  failing: { icon: XCircle, cls: "text-danger-text", label: "Failing" },
  unknown: { icon: CircleDashed, cls: "text-muted-foreground", label: "Not run" },
} as const;

export default function DashboardPage() {
  const { user } = useAuth();
  const { series } = useChartColors();
  const q = useQuery({ queryKey: ["overview"], queryFn: () => api.get<Overview>("/analytics/overview") });

  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const d = q.data;
  const families = d ? Array.from(new Set(d.weekly_by_portal.flatMap((r) => Object.keys(r).filter((k) => k !== "period")))) : [];
  const famSeries = families.map((f) => ({ key: f, label: FAMILY_LABELS[f] ?? f }));
  const weekly = d?.weekly_by_portal.map((r) => Object.fromEntries([["period", r.period], ...families.map((f) => [f, Number(r[f] ?? 0)])])) ?? [];
  const greeting = (() => {
    const h = Number(new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Kolkata", hour: "numeric", hour12: false }).format(new Date()));
    return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
  })();

  return (
    <div className="flex flex-col gap-6">
      <PageHeader title={`${greeting}, ${user?.name?.split(" ")[0] ?? ""}`} description="What needs your attention today across all portals." />

      <section aria-label="Key figures" className="grid grid-cols-2 gap-3 md:gap-4 lg:grid-cols-3 xl:grid-cols-5">
        {!d ? (
          Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-28" />)
        ) : (
          <>
            <Kpi label="New relevant today" value={num(d.kpis.new_relevant_today)} hint="Relevance ≥ 40, published today" icon={<Sparkles className="size-5" />} href="/tenders?tab=fresh&relevance_min=40" />
            <Kpi label="Closing in 7 days" value={num(d.kpis.closing_7d_tracked)} hint="Tracked bids only" icon={<AlarmClock className="size-5" />} href="/tracker" />
            <Kpi label="Open value matching" value={inrShort(d.kpis.open_value_matching)} hint="Open tenders, relevance ≥ 40" icon={<IndianRupee className="size-5" />} href="/tenders?tab=live&relevance_min=40" />
            <Kpi label="Win rate (12 months)" value={pct(d.kpis.win_rate_12m)} hint="Won ÷ (won + lost)" icon={<Trophy className="size-5" />} href="/analytics?tab=performance" />
            <Kpi label="Results pending" value={num(d.kpis.results_pending)} hint="In the Results Queue" icon={<Inbox className="size-5" />} href="/results-queue" />
          </>
        )}
      </section>

      <div className="grid gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle>Closing soon — tracked</CardTitle>
            <Button asChild variant="link" size="sm">
              <Link href="/tracker">
                Bid Tracker <ArrowRight />
              </Link>
            </Button>
          </CardHeader>
          {!d ? (
            <CardContent>
              <Skeleton className="h-64" />
            </CardContent>
          ) : d.closing_soon.length === 0 ? (
            <EmptyState title="Nothing closing this week" description="Tracked bids closing in the next 7 days show up here." />
          ) : (
            <ul className="divide-y divide-border">{d.closing_soon.map((t) => <TenderMiniRow key={t.id} t={t} />)}</ul>
          )}
        </Card>
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle>New for you</CardTitle>
            <Button asChild variant="link" size="sm">
              <Link href="/tenders?tab=fresh&sort=relevance">
                All fresh tenders <ArrowRight />
              </Link>
            </Button>
          </CardHeader>
          {!d ? (
            <CardContent>
              <Skeleton className="h-64" />
            </CardContent>
          ) : d.new_for_you.length === 0 ? (
            <EmptyState title="No new matches yet" description="Tenders that match your alert keywords appear here as portals are crawled." action={<Button asChild variant="secondary"><Link href="/alerts/new">Create an alert</Link></Button>} />
          ) : (
            <ul className="divide-y divide-border">{d.new_for_you.map((t) => <TenderMiniRow key={t.id} t={t} words={t.matched} />)}</ul>
          )}
        </Card>
      </div>

      <div className="grid gap-6 xl:grid-cols-3">
        {d ? (
          <>
            <ChartCard
              className="xl:col-span-2"
              title="New tenders per week, by portal type"
              description="Last 13 weeks"
              legend={<Legend series={famSeries} colors={series} />}
              table={{
                columns: [{ key: "period", label: "Week of", format: (v) => periodLabel(String(v)) }, ...famSeries.map((s) => ({ key: s.key, label: s.label, numeric: true }))],
                rows: weekly,
              }}
            >
              <BarsChart data={weekly} xKey="period" series={famSeries} stacked xFormat={periodLabel} />
            </ChartCard>
            <ChartCard
              title="Open value by state"
              description="Relevant open tenders"
              table={{
                columns: [
                  { key: "state", label: "State" },
                  { key: "count", label: "Tenders", numeric: true },
                  { key: "value", label: "Value", numeric: true, format: (v) => inrShort(Number(v)) },
                ],
                rows: d.value_by_state,
              }}
            >
              <HBarsChart data={d.value_by_state} labelKey="state" valueKey="value" valueLabel="Open value" format={inrShort} />
            </ChartCard>
            <ChartCard
              className="xl:col-span-2"
              title="Our wins and losses"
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
            <Card>
              <CardHeader className="flex flex-row items-center justify-between">
                <CardTitle>Source health</CardTitle>
                <Button asChild variant="link" size="sm">
                  <Link href="/sources">
                    Sources <ArrowRight />
                  </Link>
                </Button>
              </CardHeader>
              <CardContent>
                <ul className="flex flex-col gap-2">
                  {d.source_health.map((s) => {
                    const h = HEALTH[s.health as keyof typeof HEALTH] ?? HEALTH.unknown;
                    return (
                      <li key={s.family} className="flex items-center gap-3 rounded-[var(--radius-input)] border border-border px-3 py-2">
                        <h.icon className={cn("size-4", h.cls)} aria-hidden />
                        <span className="flex-1 text-sm font-medium">{FAMILY_LABELS[s.family] ?? s.family}</span>
                        <span className="text-xs text-muted-foreground">
                          {s.portals} portal{s.portals === 1 ? "" : "s"}
                        </span>
                        <Tooltip content={s.last_run_at ? `Last run ${relative(s.last_run_at)}` : "Never run"}>
                          <span tabIndex={0} className={cn("text-xs font-medium", h.cls)}>
                            {h.label}
                          </span>
                        </Tooltip>
                      </li>
                    );
                  })}
                </ul>
              </CardContent>
            </Card>
          </>
        ) : (
          <>
            <Skeleton className="h-80 xl:col-span-2" />
            <Skeleton className="h-80" />
          </>
        )}
      </div>
    </div>
  );
}
