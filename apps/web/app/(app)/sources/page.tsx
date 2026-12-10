"use client";

import type { CrawlRunOut, ScrapingStatus, SelectorTestOut, SourceOut } from "@tenderpulse/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, CircleAlert, CircleDashed, Database, Globe, History, Hourglass, Pause, Play, Plus, ShieldCheck, Square, XCircle } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { DemoBadge } from "@/components/tenders/chips";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogFooter, Sheet } from "@/components/ui/overlays";
import { Badge, Card, Skeleton, Switch, Tooltip } from "@/components/ui/primitives";
import { EmptyState, ErrorState, PageHeader, TableSkeleton } from "@/components/ui/states";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { dateTime, FAMILY_LABELS, num, relative } from "@/lib/format";
import { errMsg } from "@/lib/hooks";
import { cn } from "@/lib/utils";

const HEALTH = {
  ok: { icon: CheckCircle2, cls: "text-success-text", label: "Healthy" },
  degraded: { icon: CircleAlert, cls: "text-warning-text", label: "Degraded" },
  failing: { icon: XCircle, cls: "text-danger-text", label: "Failing" },
  warning: { icon: CircleAlert, cls: "text-warning-text", label: "Warning" },
  down: { icon: XCircle, cls: "text-danger-text", label: "Down" },
} as const;

// Cron to words, e.g. every-3-hours -> "Every 3 h", minute 10 at hours 9,17 -> "Daily 09:10, 17:10". Falls back to the raw expression.
function humanCron(cron: string | null | undefined): string {
  if (!cron) return "Manual";
  const p = cron.trim().split(/\s+/);
  if (p.length !== 5 || p.slice(2).some((x) => x !== "*")) return cron;
  const [m, h] = p;
  if (!/^\d+$/.test(m)) return cron;
  if (h === "*") return "Every hour";
  const every = h.match(/^\*\/(\d+)$/);
  if (every) return `Every ${every[1]} h`;
  if (/^\d+(,\d+)*$/.test(h)) return "Daily " + h.split(",").map((x) => `${x.padStart(2, "0")}:${m.padStart(2, "0")}`).join(", ");
  return cron;
}

const RUN_TONE: Record<string, "success" | "danger" | "neutral" | "warning" | "info"> = {
  success: "success", failed: "danger", skipped: "neutral", partial: "warning", running: "info", queued: "info", stopping: "warning", stopped: "neutral",
};
const ACTIVE = new Set(["queued", "running", "stopping"]);

function timeOnly(iso: string): string {
  return new Date(iso).toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata" });
}

function SafetyBar({ status, isManager, isAdmin }: { status: ScrapingStatus; isManager: boolean; isAdmin: boolean }) {
  const qc = useQueryClient();
  const [cap, setCap] = useState(String(status.daily_request_cap));
  const done = (r: ScrapingStatus) => {
    qc.setQueryData(["sources", "scraping"], r);
    qc.invalidateQueries({ queryKey: ["sources"] });
  };
  const toggle = useMutation({
    mutationFn: () => api.post<ScrapingStatus>(status.paused ? "/sources/scraping/resume" : "/sources/scraping/pause"),
    onSuccess: (r) => {
      toast.success(r.paused ? "Scraping paused" : "Scraping resumed", {
        description: r.paused ? "Scheduled runs are skipped and running crawls stop within a few seconds." : "Portals run again on their schedules.",
      });
      done(r);
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const saveCap = useMutation({
    mutationFn: () => api.patch<ScrapingStatus>("/sources/scraping", { daily_request_cap: Number(cap) }),
    onSuccess: (r) => {
      toast.success("Daily limit saved");
      done(r);
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  return (
    <Card className={cn("flex flex-wrap items-center gap-x-4 gap-y-2 p-3 text-sm", status.paused && "border-warning bg-warning-soft/40")}>
      {status.paused ? (
        <p className="flex items-center gap-2 font-medium text-warning-text">
          <Pause className="size-4" aria-hidden /> Scraping is paused{status.paused_by ? ` by ${status.paused_by}` : ""}
          {status.paused_at ? ` since ${timeOnly(status.paused_at)}` : ""}. Scheduled runs are skipped.
        </p>
      ) : (
        <p className="flex items-center gap-2 text-muted-foreground">
          <ShieldCheck className="size-4 text-success-text" aria-hidden />
          Polite fetching: 1 request/second per portal, one run at a time, 6-hour back-off if a portal refuses us
          {status.running > 0 && <Badge tone="info">{status.running} running</Badge>}
        </p>
      )}
      <div className="ml-auto flex flex-wrap items-center gap-2">
        {isAdmin && (
          <form
            className="flex items-center gap-1.5"
            onSubmit={(e) => {
              e.preventDefault();
              saveCap.mutate();
            }}
          >
            <label htmlFor="cap" className="text-xs text-muted-foreground whitespace-nowrap">
              Daily limit per portal
            </label>
            <Input id="cap" type="number" min={100} max={50000} step={100} className="h-8 w-24" value={cap} onChange={(e) => setCap(e.target.value)} />
            {Number(cap) !== status.daily_request_cap && (
              <Button type="submit" size="sm" variant="secondary" loading={saveCap.isPending}>
                Save
              </Button>
            )}
          </form>
        )}
        {!isAdmin && <span className="text-xs text-muted-foreground">Daily limit {num(status.daily_request_cap)} requests per portal</span>}
        {isManager && (
          <Button variant={status.paused ? "primary" : "secondary"} size="sm" onClick={() => toggle.mutate()} loading={toggle.isPending}>
            {status.paused ? <Play /> : <Pause />} {status.paused ? "Resume all" : "Pause all"}
          </Button>
        )}
      </div>
    </Card>
  );
}

function RunsSheet({ source, onClose }: { source: SourceOut | null; onClose: () => void }) {
  const q = useQuery({
    queryKey: ["sources", "runs", source?.id],
    queryFn: () => api.get<CrawlRunOut[]>(`/sources/${source!.id}/runs`),
    enabled: !!source,
    refetchInterval: (query) => (query.state.data?.some((r) => ACTIVE.has(r.status)) ? 5000 : false),
  });
  return (
    <Sheet open={!!source} onOpenChange={(o) => !o && onClose()} title={`Run history — ${source?.name ?? ""}`} description={source?.base_url} className="sm:max-w-xl">
      {!q.data ? (
        <Skeleton className="h-64" />
      ) : q.data.length === 0 ? (
        <EmptyState icon={<History className="size-6" />} title="No runs yet" description="Press “Run now” or wait for the schedule." />
      ) : (
        <ol className="flex flex-col gap-3">
          {q.data.map((r) => (
            <li key={r.id} className="rounded-[var(--radius-input)] border border-border p-3">
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <Badge tone={RUN_TONE[r.status] ?? "neutral"} className="capitalize">
                  {r.status}
                </Badge>
                <span>{dateTime(r.started_at)}</span>
                <span className="ml-auto text-xs text-muted-foreground">
                  +{r.items_new} new · {r.items_updated} updated · {r.errors} errors
                </span>
              </div>
              {r.log && <pre className="mt-2 max-h-40 overflow-auto rounded bg-muted p-2 font-mono text-xs whitespace-pre-wrap">{r.log}</pre>}
            </li>
          ))}
        </ol>
      )}
    </Sheet>
  );
}

const SELECTOR_FIELDS = [
  { key: "row", label: "Row (one per tender)", placeholder: "table#tenders tbody tr", required: true },
  { key: "title", label: "Title", placeholder: "td:nth-child(2)", required: true },
  { key: "link", label: "Link (href)", placeholder: "td:nth-child(2) a", required: false },
  { key: "ref_no", label: "Reference no", placeholder: "td:nth-child(1)", required: false },
  { key: "deadline", label: "Deadline", placeholder: "td:nth-child(4)", required: false },
  { key: "value", label: "Value", placeholder: "td:nth-child(5)", required: false },
];

function AddSourceDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient();
  const [form, setForm] = useState({ name: "", base_url: "", state: "", schedule_cron: "0 */4 * * *" });
  const [sel, setSel] = useState<Record<string, string>>({});
  const [test, setTest] = useState<SelectorTestOut | null>(null);
  const selectors = Object.fromEntries(Object.entries(sel).filter(([, v]) => v.trim()));
  const runTest = useMutation({
    mutationFn: () => api.post<SelectorTestOut>("/sources/test-selectors", { url: form.base_url, selectors }),
    onSuccess: setTest,
    onError: (e) => toast.error(errMsg(e)),
  });
  const create = useMutation({
    mutationFn: () => api.post("/sources", { ...form, state: form.state || null, selectors }),
    onSuccess: () => {
      toast.success("Source added (disabled until you switch it on)");
      qc.invalidateQueries({ queryKey: ["sources"] });
      onOpenChange(false);
      setForm({ name: "", base_url: "", state: "", schedule_cron: "0 */4 * * *" });
      setSel({});
      setTest(null);
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const valid = form.name && /^https?:\/\//.test(form.base_url) && selectors.row && selectors.title;
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="Add source" description="A generic HTML tender list (e.g. an agency's tender page). Fetched politely; robots.txt is respected." className="sm:max-w-2xl">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Name" htmlFor="sn">
            <Input id="sn" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="e.g. HAREDA tenders" />
          </Field>
          <Field label="State (optional)" htmlFor="ss">
            <Input id="ss" value={form.state} onChange={(e) => setForm({ ...form, state: e.target.value })} />
          </Field>
          <Field label="List page URL" htmlFor="su" className="sm:col-span-2">
            <Input id="su" type="url" value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} placeholder="https://…/tenders" />
          </Field>
          <Field label="Schedule (cron, IST)" htmlFor="sc" hint="Default: every 4 hours">
            <Input id="sc" className="font-mono" value={form.schedule_cron} onChange={(e) => setForm({ ...form, schedule_cron: e.target.value })} />
          </Field>
        </div>
        <fieldset className="mt-2">
          <legend className="mb-2 text-sm font-semibold">CSS selectors</legend>
          <div className="grid gap-3 sm:grid-cols-2">
            {SELECTOR_FIELDS.map((s) => (
              <Field key={s.key} label={s.label + (s.required ? " *" : "")} htmlFor={`sel-${s.key}`}>
                <Input id={`sel-${s.key}`} className="font-mono text-xs" placeholder={s.placeholder} value={sel[s.key] ?? ""} onChange={(e) => setSel({ ...sel, [s.key]: e.target.value })} />
              </Field>
            ))}
          </div>
        </fieldset>
        {test && (
          <div className={cn("mt-2 rounded-[var(--radius-input)] p-3 text-sm", test.ok ? "bg-success-soft" : "bg-danger-soft")}>
            {test.ok ? (
              <>
                <p className="font-medium text-success-text">Found {test.count} rows. First {test.sample.length}:</p>
                <div className="mt-2 max-h-48 overflow-auto">
                  <table className="w-full text-xs">
                    <caption className="sr-only">Selector test sample</caption>
                    <thead>
                      <tr>
                        {Object.keys(test.sample[0] ?? {}).map((k) => (
                          <th key={k} scope="col" className="px-1 py-1 text-left font-medium">
                            {k}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {test.sample.map((r, i) => (
                        <tr key={i} className="border-t border-border/50">
                          {Object.values(r).map((v, j) => (
                            <td key={j} className="max-w-48 truncate px-1 py-1">
                              {v ?? "—"}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            ) : (
              <p className="text-danger-text">{test.error ?? "No rows matched"}</p>
            )}
          </div>
        )}
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button variant="secondary" onClick={() => runTest.mutate()} loading={runTest.isPending} disabled={!valid}>
            Test selectors
          </Button>
          <Button variant="primary" onClick={() => create.mutate()} loading={create.isPending} disabled={!valid}>
            Add source
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export default function SourcesPage() {
  const qc = useQueryClient();
  const { can } = useAuth();
  const isManager = can("admin", "manager");
  const isAdmin = can("admin");
  const [runs, setRuns] = useState<SourceOut | null>(null);
  const [add, setAdd] = useState(false);
  const [watching, setWatching] = useState(false);
  const q = useQuery({
    queryKey: ["sources"],
    queryFn: () => api.get<SourceOut[]>("/sources"),
    refetchInterval: (query) => (watching || query.state.data?.some((x) => x.active_run) ? 10000 : false),
  });
  const status = useQuery({ queryKey: ["sources", "scraping"], queryFn: () => api.get<ScrapingStatus>("/sources/scraping"), refetchInterval: 30000 });
  const stop = useMutation({
    mutationFn: (id: string) => api.post<CrawlRunOut | null>(`/sources/${id}/stop`),
    onSuccess: (r) => {
      toast.success(r ? "Stopping" : "Nothing running", { description: r ? "The crawl stops after its current request and keeps what it saved." : undefined });
      qc.invalidateQueries({ queryKey: ["sources"] });
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const retry = useMutation({
    mutationFn: (id: string) => api.post(`/sources/${id}/clear-cooldown`),
    onSuccess: () => {
      toast.success("Back-off cleared", { description: "The portal runs again at its next scheduled time, or press Run." });
      qc.invalidateQueries({ queryKey: ["sources"] });
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const toggle = useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) => api.patch(`/sources/${id}`, { enabled }),
    onSuccess: (_r, v) => {
      toast.success(v.enabled ? "Source enabled" : "Source disabled");
      qc.invalidateQueries({ queryKey: ["sources"] });
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const run = useMutation({
    mutationFn: (id: string) => api.post<CrawlRunOut>(`/sources/${id}/run`),
    onSuccess: (r) => {
      if (ACTIVE.has(r.status)) {
        toast.success("Crawl started", { description: "It runs in the background and can take several minutes. Open “Run history” to follow it." });
        setWatching(true);
        setTimeout(() => setWatching(false), 30 * 60 * 1000);
      } else if (r.status === "skipped") {
        toast.message("Not run", { description: r.log.split("\n").pop()?.replace(/^Not run: /, "") });
      } else {
        toast.error(`Run ${r.status}`, { description: r.log.split("\n").pop() });
      }
      qc.invalidateQueries({ queryKey: ["sources"] });
    },
    onError: (e) => toast.error(errMsg(e)),
  });

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="Sources"
        description="Every portal we watch. GeM needs an Indian IP; CAPTCHA-gated pages go to the Results Queue — we never bypass them."
        actions={
          isAdmin && (
            <Button variant="primary" onClick={() => setAdd(true)}>
              <Plus /> Add source
            </Button>
          )
        }
      />
      {status.data && <SafetyBar key={status.data.daily_request_cap} status={status.data} isManager={isManager} isAdmin={isAdmin} />}
      {q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data ? (
        <TableSkeleton rows={10} cols={7} />
      ) : q.data.length === 0 ? (
        <EmptyState icon={<Database className="size-6" />} title="No sources" description="Portals from scrapers/portals.yaml load automatically. Reload the page if this stays empty." />
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full min-w-[980px] text-sm">
            <caption className="sr-only">Sources</caption>
            <thead className="bg-muted text-xs text-muted-foreground">
              <tr>
                <th scope="col" className="px-4 py-2 text-left font-medium">Portal</th>
                <th scope="col" className="px-3 py-2 text-left font-medium">Family</th>
                <th scope="col" className="px-3 py-2 text-left font-medium">State</th>
                <th scope="col" className="px-3 py-2 text-left font-medium">Enabled</th>
                <th scope="col" className="px-3 py-2 text-left font-medium">Schedule</th>
                <th scope="col" className="px-3 py-2 text-left font-medium">Last run</th>
                <th scope="col" className="px-3 py-2 text-right font-medium whitespace-nowrap">Tenders (7 d)</th>
                <th scope="col" className="px-3 py-2 text-left font-medium">Health</th>
                <th scope="col" className="px-3 py-2 text-right font-medium">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {q.data.map((s) => {
                const h = HEALTH[s.health as keyof typeof HEALTH] ?? { icon: CircleDashed, cls: "text-muted-foreground", label: s.health };
                return (
                  <tr key={s.id} className="border-t border-border">
                    <td className="px-4 py-2.5 whitespace-nowrap">
                      <a href={s.base_url} target="_blank" rel="noreferrer" className="font-medium hover:underline">
                        {s.name}
                      </a>
                      <span className="ml-1.5 font-mono text-xs text-muted-foreground max-xl:hidden">{s.code}</span>
                      {s.requires_india_ip && (
                        <Tooltip content="Needs an Indian IP — skipped gracefully when blocked">
                          <span tabIndex={0} className="ml-1.5 inline-flex">
                            <Badge tone="info" className="gap-1">
                              <Globe className="size-3" /> India IP
                            </Badge>
                          </span>
                        </Tooltip>
                      )}
                      <DemoBadge show={s.is_demo} />
                    </td>
                    <td className="px-3 py-2.5 whitespace-nowrap">{FAMILY_LABELS[s.family] ?? s.family}</td>
                    <td className="px-3 py-2.5 whitespace-nowrap">{s.state ?? "All India"}</td>
                    <td className="px-3 py-2.5">
                      <Switch checked={s.enabled} disabled={!isManager || toggle.isPending} onCheckedChange={(v) => toggle.mutate({ id: s.id, enabled: v })} aria-label={`${s.name} enabled`} />
                    </td>
                    <td className="px-3 py-2.5 whitespace-nowrap">
                      <span title={s.schedule_cron ?? undefined}>{humanCron(s.schedule_cron)}</span>
                    </td>
                    <td className="px-3 py-2.5 whitespace-nowrap">
                      {s.active_run ? (
                        <Badge tone={RUN_TONE[s.active_run] ?? "info"} className="capitalize">
                          {s.active_run}…
                        </Badge>
                      ) : s.last_run_at ? (
                        <Tooltip content={dateTime(s.last_run_at)}>
                          <span tabIndex={0}>
                            {relative(s.last_run_at)}
                            {s.last_status && <span className="ml-1 text-xs text-muted-foreground">({s.last_status})</span>}
                          </span>
                        </Tooltip>
                      ) : (
                        <span className="text-muted-foreground">Never</span>
                      )}
                      {s.requests_today > 0 && <span className="block text-xs text-muted-foreground">{num(s.requests_today)} requests today</span>}
                    </td>
                    <td className="num px-3 py-2.5 text-right">
                      {num(s.tenders_total)} <span className="text-xs text-muted-foreground">({num(s.tenders_7d)})</span>
                    </td>
                    <td className="px-3 py-2.5">
                      {s.cooldown_until ? (
                        <Tooltip content={s.cooldown_reason ?? "The portal refused our requests"}>
                          <span tabIndex={0} className="inline-flex items-center gap-1 text-xs font-medium whitespace-nowrap text-warning-text">
                            <Hourglass className="size-4" aria-hidden /> Backing off until {timeOnly(s.cooldown_until)}
                          </span>
                        </Tooltip>
                      ) : (
                        <span className={cn("inline-flex items-center gap-1 text-xs font-medium whitespace-nowrap", h.cls)}>
                          <h.icon className="size-4" aria-hidden /> {h.label}
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2.5">
                      <div className="flex justify-end gap-1">
                        <Tooltip content="Run history">
                          <Button variant="ghost" size="icon-sm" aria-label={`Run history for ${s.name}`} onClick={() => setRuns(s)}>
                            <History />
                          </Button>
                        </Tooltip>
                        {isAdmin && s.cooldown_until && (
                          <Button variant="ghost" size="sm" onClick={() => retry.mutate(s.id)} loading={retry.isPending && retry.variables === s.id}>
                            Try again now
                          </Button>
                        )}
                        {isManager &&
                          (s.active_run === "queued" || s.active_run === "running" ? (
                            <Button variant="secondary" size="sm" onClick={() => stop.mutate(s.id)} loading={stop.isPending && stop.variables === s.id}>
                              <Square /> Stop
                            </Button>
                          ) : (
                            <Button
                              variant="secondary"
                              size="sm"
                              disabled={s.active_run === "stopping"}
                              onClick={() => run.mutate(s.id)}
                              loading={run.isPending && run.variables === s.id}
                            >
                              <Play /> Run
                            </Button>
                          ))}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </Card>
      )}
      <RunsSheet source={runs} onClose={() => setRuns(null)} />
      <AddSourceDialog open={add} onOpenChange={setAdd} />
    </div>
  );
}
