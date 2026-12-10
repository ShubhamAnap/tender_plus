"use client";

import type { CompetitorProfile } from "@tenderpulse/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Eye, EyeOff, Pencil, Scale, X } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { ChartCard, HBarsChart, Legend, LinesChart, periodLabel, useChartColors } from "@/components/charts/chart";
import { DemoBadge, RankMedal } from "@/components/tenders/chips";
import { Button } from "@/components/ui/button";
import { Field, Input, NativeSelect, Textarea } from "@/components/ui/input";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/overlays";
import { Badge, Card, CardContent, CardHeader, CardTitle, Skeleton } from "@/components/ui/primitives";
import { ErrorState } from "@/components/ui/states";
import { api } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { dateOnly, inr, inrShort, num, pct } from "@/lib/format";
import { errMsg } from "@/lib/hooks";
import { cn } from "@/lib/utils";

function Kpi({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <Card>
      <CardContent className="pt-4">
        <p className="text-sm text-muted-foreground">{label}</p>
        <p className="num mt-1 text-xl font-semibold whitespace-nowrap">{value}</p>
        {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
      </CardContent>
    </Card>
  );
}

function EditDialog({ c, open, onOpenChange }: { c: CompetitorProfile; open: boolean; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient();
  const [form, setForm] = useState({ name: c.name, aliases: c.aliases, gstin: c.gstin ?? "", state: c.state ?? "", notes: c.notes ?? "" });
  const [alias, setAlias] = useState("");
  const m = useMutation({
    mutationFn: () => api.patch(`/competitors/${c.id}`, { ...form, gstin: form.gstin || null, state: form.state || null, notes: form.notes || null }),
    onSuccess: () => {
      toast.success("Competitor updated");
      qc.invalidateQueries({ queryKey: ["competitors"] });
      onOpenChange(false);
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="Edit competitor" description="Aliases are used to match new results to this company.">
        <div className="flex flex-col gap-3">
          <Field label="Name" htmlFor="cn">
            <Input id="cn" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </Field>
          <div>
            <p className="mb-1.5 text-sm font-medium">Aliases</p>
            <div className="flex flex-wrap gap-1.5">
              {form.aliases.map((a) => (
                <Badge key={a} tone="neutral" className="gap-1">
                  {a}
                  <button type="button" aria-label={`Remove alias ${a}`} onClick={() => setForm({ ...form, aliases: form.aliases.filter((x) => x !== a) })}>
                    <X className="size-3" />
                  </button>
                </Badge>
              ))}
            </div>
            <div className="mt-2 flex gap-2">
              <Input value={alias} onChange={(e) => setAlias(e.target.value)} placeholder="Add alias" aria-label="New alias" />
              <Button
                variant="secondary"
                onClick={() => {
                  if (alias.trim() && !form.aliases.includes(alias.trim())) setForm({ ...form, aliases: [...form.aliases, alias.trim()] });
                  setAlias("");
                }}
              >
                Add
              </Button>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Field label="GSTIN" htmlFor="gst">
              <Input id="gst" value={form.gstin} onChange={(e) => setForm({ ...form, gstin: e.target.value.toUpperCase() })} />
            </Field>
            <Field label="State" htmlFor="cs">
              <Input id="cs" value={form.state} onChange={(e) => setForm({ ...form, state: e.target.value })} />
            </Field>
          </div>
          <Field label="Notes" htmlFor="cno">
            <Textarea id="cno" rows={3} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />
          </Field>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button variant="primary" onClick={() => m.mutate()} loading={m.isPending}>
            Save
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function WatchButton({ c }: { c: CompetitorProfile }) {
  const qc = useQueryClient();
  const m = useMutation({
    mutationFn: (watched: boolean) => api.patch(`/competitors/${c.id}`, { watched }),
    onSuccess: (_d, watched) => {
      toast.success(watched ? `Watching ${c.name}` : `Stopped watching ${c.name}`, {
        description: watched ? "Everyone in your team gets a result alert when they bid." : undefined,
      });
      qc.invalidateQueries({ queryKey: ["competitors"] });
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  return (
    <Button variant={c.watched ? "primary" : "secondary"} aria-pressed={c.watched} loading={m.isPending} onClick={() => m.mutate(!c.watched)}>
      {c.watched ? <EyeOff /> : <Eye />} {c.watched ? "Unwatch" : "Watch"}
    </Button>
  );
}

export default function CompetitorProfilePage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const canEdit = useCanEdit();
  const { series } = useChartColors();
  const q = useQuery({ queryKey: ["competitors", "profile", id], queryFn: () => api.get<CompetitorProfile>(`/competitors/${id}`) });
  const [edit, setEdit] = useState(false);
  const items = useMemo(() => Array.from(new Set(q.data?.price_history.map((p) => p.item) ?? [])), [q.data]);
  const [item, setItem] = useState<string | null>(null);
  const activeItem = item ?? items[0] ?? null;

  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const c = q.data;
  if (!c)
    return (
      <div className="flex flex-col gap-4">
        <Skeleton className="h-10 w-1/2" />
        <Skeleton className="h-24" />
        <Skeleton className="h-80" />
      </div>
    );

  const timeline = c.timeline.map((t) => ({ period: t.period, won: t.values.won ?? 0, lost: t.values.lost ?? 0 }));
  const prices = c.price_history.filter((p) => p.item === activeItem).map((p) => ({ date: p.date ? p.date.slice(0, 10) : "", price: p.unit_price, rank: p.rank }));
  const s = c.h2h_summary;

  return (
    <div className="flex flex-col gap-5">
      <Button variant="link" size="sm" className="self-start px-0" onClick={() => router.back()}>
        <ArrowLeft /> Back
      </Button>
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="flex flex-wrap items-center gap-2 text-2xl font-semibold tracking-tight">
            {c.name}
            {c.is_us && <Badge tone="primary">Us</Badge>}
            {c.watched && <Badge tone="info">Watched</Badge>}
            <DemoBadge show={c.is_demo} />
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {[c.state, c.gstin && `GSTIN ${c.gstin}`].filter(Boolean).join(" · ") || "No state / GSTIN recorded"}
            {c.aliases.length > 0 && <> · also seen as {c.aliases.join(", ")}</>}
          </p>
          {c.notes && <p className="mt-2 max-w-2xl rounded-[var(--radius-input)] bg-muted p-2 text-sm">{c.notes}</p>}
        </div>
        <div className="flex gap-2">
          <Button asChild variant="secondary">
            <Link href={`/competitors/compare?ids=${c.id}`}>
              <Scale /> Compare
            </Link>
          </Button>
          <Button asChild variant="secondary">
            <Link href={`/results?bidder=${c.id}&bidder_name=${encodeURIComponent(c.name)}`}>All results</Link>
          </Button>
          {canEdit && !c.is_us && <WatchButton c={c} />}
          {canEdit && (
            <Button variant="secondary" onClick={() => setEdit(true)}>
              <Pencil /> Edit
            </Button>
          )}
        </div>
      </header>

      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5" aria-label="Key figures">
        <Kpi label="Tenders bid" value={num(c.participated)} />
        <Kpi label="Wins" value={num(c.wins)} />
        <Kpi label="Win rate" value={pct(c.win_rate)} />
        <Kpi label="Avg discount vs estimate" value={c.avg_discount_pct === null ? "—" : `${c.avg_discount_pct.toFixed(1)}%`} />
        <Kpi label="Total value won" value={inrShort(c.total_won_value)} />
      </section>

      <div className="grid gap-6 xl:grid-cols-2">
        <ChartCard
          title="Wins and losses over time"
          description="By month of result"
          legend={<Legend series={[{ key: "won", label: "Won" }, { key: "lost", label: "Lost" }]} colors={series} />}
          table={{
            columns: [
              { key: "period", label: "Month", format: (v) => periodLabel(String(v)) },
              { key: "won", label: "Won", numeric: true },
              { key: "lost", label: "Lost", numeric: true },
            ],
            rows: timeline,
          }}
        >
          <LinesChart data={timeline} xKey="period" xFormat={periodLabel} series={[{ key: "won", label: "Won" }, { key: "lost", label: "Lost" }]} />
        </ChartCard>
        {!c.is_us && (
          <Card>
            <CardHeader>
              <CardTitle>Head-to-head vs Enertech</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-4">
              <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div className="rounded-[var(--radius-input)] bg-muted p-3">
                  <dt className="text-xs text-muted-foreground">Both bid</dt>
                  <dd className="num text-xl font-semibold">{num(s.both_bid ?? 0)}</dd>
                </div>
                <div className="rounded-[var(--radius-input)] bg-success-soft p-3">
                  <dt className="text-xs text-success-text">We won</dt>
                  <dd className="num text-xl font-semibold text-success-text">{num(s.we_won ?? 0)}</dd>
                </div>
                <div className="rounded-[var(--radius-input)] bg-danger-soft p-3">
                  <dt className="text-xs text-danger-text">They won</dt>
                  <dd className="num text-xl font-semibold text-danger-text">{num(s.they_won ?? 0)}</dd>
                </div>
                <div className="rounded-[var(--radius-input)] bg-muted p-3">
                  <dt className="text-xs text-muted-foreground">Avg price gap</dt>
                  <dd className="num text-xl font-semibold">{s.avg_gap_pct == null ? "—" : `${s.avg_gap_pct > 0 ? "+" : ""}${s.avg_gap_pct.toFixed(1)}%`}</dd>
                </div>
              </dl>
              <p className="text-xs text-muted-foreground">Price gap = our price vs theirs on tenders we both bid. Positive means we were more expensive.</p>
              <div className="max-h-64 overflow-auto">
                <table className="w-full text-sm">
                  <caption className="sr-only">Head to head tenders</caption>
                  <thead className="sticky top-0 bg-card text-xs text-muted-foreground">
                    <tr>
                      <th scope="col" className="py-1.5 text-left font-medium">Tender</th>
                      <th scope="col" className="py-1.5 text-left font-medium">Them</th>
                      <th scope="col" className="py-1.5 text-left font-medium">Us</th>
                      <th scope="col" className="py-1.5 text-right font-medium">Gap</th>
                    </tr>
                  </thead>
                  <tbody>
                    {c.head_to_head.map((h) => (
                      <tr key={h.tender_id} className="border-t border-border">
                        <td className="max-w-64 py-2 pr-2">
                          <Link href={`/tenders/${h.tender_id}?tab=results`} className="line-clamp-1 hover:underline">
                            {h.tender_title}
                          </Link>
                          <span className="text-xs text-muted-foreground">
                            {dateOnly(h.date)} · {h.winner === "us" ? "we won" : h.winner === "them" ? "they won" : "someone else won"}
                          </span>
                        </td>
                        <td className="py-2">
                          <RankMedal rank={h.their_rank} />
                        </td>
                        <td className="py-2">
                          <RankMedal rank={h.our_rank} />
                        </td>
                        <td className={cn("num py-2 text-right", (h.gap_pct ?? 0) > 0 ? "text-danger-text" : "text-success-text")}>
                          {h.gap_pct === null ? "—" : `${h.gap_pct > 0 ? "+" : ""}${h.gap_pct.toFixed(1)}%`}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>
        )}
        <ChartCard
          title="Top buyers"
          description="Tenders bid per buyer"
          table={{ columns: [{ key: "label", label: "Buyer" }, { key: "value", label: "Tenders", numeric: true }], rows: c.top_buyers }}
          height={Math.max(160, c.top_buyers.length * 30)}
        >
          <HBarsChart data={c.top_buyers.map((b) => ({ ...b, label: b.label.length > 28 ? b.label.slice(0, 27) + "…" : b.label }))} labelKey="label" valueKey="value" valueLabel="Tenders" />
        </ChartCard>
        <ChartCard
          title="States"
          description="Tenders bid per state"
          table={{ columns: [{ key: "label", label: "State" }, { key: "value", label: "Tenders", numeric: true }], rows: c.states }}
          height={Math.max(160, c.states.length * 30)}
        >
          <HBarsChart data={c.states} labelKey="label" valueKey="value" valueLabel="Tenders" />
        </ChartCard>
        <ChartCard
          title="Price history"
          description="Unit price quoted per item"
          actions={
            items.length > 1 && (
              <NativeSelect aria-label="Item" value={activeItem ?? ""} onChange={(e) => setItem(e.target.value)} className="h-8 w-52 text-xs">
                {items.map((i) => (
                  <option key={i}>{i}</option>
                ))}
              </NativeSelect>
            )
          }
          table={{
            columns: [
              { key: "date", label: "Date", format: (v) => dateOnly(String(v)) },
              { key: "price", label: "Unit price", numeric: true, format: (v) => inr(Number(v)) },
              { key: "rank", label: "Rank", numeric: true, format: (v) => (v ? `L${v}` : "—") },
            ],
            rows: prices,
          }}
        >
          <LinesChart data={prices} xKey="date" xFormat={(d) => dateOnly(d)} series={[{ key: "price", label: "Unit price" }]} format={inrShort} />
        </ChartCard>
        <ChartCard
          title="Categories"
          table={{ columns: [{ key: "label", label: "Category" }, { key: "value", label: "Tenders", numeric: true }], rows: c.categories }}
          height={Math.max(120, c.categories.length * 34)}
        >
          <HBarsChart data={c.categories} labelKey="label" valueKey="value" valueLabel="Tenders" />
        </ChartCard>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Recent results</CardTitle>
        </CardHeader>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <caption className="sr-only">Recent results</caption>
            <thead className="bg-muted text-xs text-muted-foreground">
              <tr>
                <th scope="col" className="px-4 py-2 text-left font-medium">Tender</th>
                <th scope="col" className="px-4 py-2 text-left font-medium">Date</th>
                <th scope="col" className="px-4 py-2 text-left font-medium">Rank</th>
                <th scope="col" className="px-4 py-2 text-right font-medium">Quoted</th>
              </tr>
            </thead>
            <tbody>
              {c.recent.map((r) => (
                <tr key={r.tender_id} className="border-t border-border">
                  <td className="max-w-xl px-4 py-2.5">
                    <Link href={`/tenders/${r.tender_id}?tab=results`} className="line-clamp-1 font-medium hover:underline">
                      {r.tender_title}
                    </Link>
                    <span className="text-xs text-muted-foreground">{r.buyer}</span>
                  </td>
                  <td className="px-4 py-2.5 whitespace-nowrap">{dateOnly(r.date)}</td>
                  <td className="px-4 py-2.5">
                    <RankMedal rank={r.rank} /> {r.is_winner && <Badge tone="success" className="ml-1">Won</Badge>}
                  </td>
                  <td className="num px-4 py-2.5 text-right">{inr(r.quoted_price)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <EditDialog key={c.id + edit} c={c} open={edit} onOpenChange={setEdit} />
    </div>
  );
}
