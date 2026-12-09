"use client";

import type { AlertLogOut, Page, ProfileOut } from "@tenderpulse/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing, MoreHorizontal, Pencil, Plus, Search, Send, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { parseAsInteger, parseAsString, useQueryState } from "nuqs";
import { Suspense, useState } from "react";
import { toast } from "sonner";
import { CHANNELS, FREQ_LABELS } from "@/components/alerts/profile-form";
import { DemoBadge } from "@/components/tenders/chips";
import { Button } from "@/components/ui/button";
import { NativeSelect } from "@/components/ui/input";
import { Confirm, Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/overlays";
import { Badge, Card, Switch, Tabs, TabsContent, TabsList, TabsTrigger, Tooltip } from "@/components/ui/primitives";
import { CardsSkeleton, EmptyState, ErrorState, PageHeader, TableSkeleton } from "@/components/ui/states";
import { api } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { dateTime, inrShort, num, relative } from "@/lib/format";
import { errMsg } from "@/lib/hooks";

function summary(p: ProfileOut) {
  const parts: string[] = [];
  if (p.states.length) parts.push(p.states.length <= 2 ? p.states.join(", ") : `${p.states.length} states`);
  if (p.portals.length) parts.push(`${p.portals.length} portal${p.portals.length > 1 ? "s" : ""}`);
  if (p.categories.length) parts.push(p.categories.join("/"));
  if (p.min_value || p.max_value) parts.push(`${p.min_value ? inrShort(p.min_value) : "any"} – ${p.max_value ? inrShort(p.max_value) : "any"}`);
  if (p.max_emd) parts.push(`EMD ≤ ${inrShort(p.max_emd)}`);
  if (p.min_days_to_deadline) parts.push(`≥ ${p.min_days_to_deadline} days left`);
  return parts.join(" · ") || "All India, all portals";
}

function ProfileCard({ p }: { p: ProfileOut }) {
  const qc = useQueryClient();
  const router = useRouter();
  const canEdit = useCanEdit();
  const [confirm, setConfirm] = useState(false);
  const toggle = useMutation({
    mutationFn: (active: boolean) => api.patch(`/alerts/profiles/${p.id}`, { active }),
    onSuccess: (_r, a) => {
      toast.success(a ? "Alert resumed" : "Alert paused");
      qc.invalidateQueries({ queryKey: ["alerts"] });
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const test = useMutation({
    mutationFn: () => api.post<{ message: string }>(`/alerts/profiles/${p.id}/test`),
    onSuccess: (r) => toast.success("Test e-mail sent", { description: `${r.message} — Mailpit: localhost:8025` }),
    onError: (e) => toast.error(errMsg(e)),
  });
  const del = useMutation({
    mutationFn: () => api.del(`/alerts/profiles/${p.id}`),
    onSuccess: () => {
      toast.success("Alert deleted");
      qc.invalidateQueries({ queryKey: ["alerts"] });
      setConfirm(false);
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  return (
    <Card className="flex flex-col gap-3 p-4">
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <Link href={`/alerts/${p.id}`} className="font-semibold hover:text-primary-text hover:underline">
            {p.name}
          </Link>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {FREQ_LABELS[p.frequency]} · by {p.user.name} <DemoBadge show={p.is_demo} />
          </p>
        </div>
        <Switch checked={p.active} disabled={!canEdit || toggle.isPending} onCheckedChange={(v) => toggle.mutate(v)} aria-label={`${p.name} active`} />
        {canEdit && (
          <Menu>
            <MenuTrigger asChild>
              <Button variant="ghost" size="icon-sm" aria-label={`More actions for ${p.name}`}>
                <MoreHorizontal />
              </Button>
            </MenuTrigger>
            <MenuContent>
              <MenuItem onSelect={() => router.push(`/alerts/${p.id}`)}>
                <Pencil /> Edit
              </MenuItem>
              <MenuItem onSelect={() => test.mutate()}>
                <Send /> Send test e-mail
              </MenuItem>
              <MenuItem onSelect={() => setConfirm(true)} className="text-danger-text">
                <Trash2 /> Delete
              </MenuItem>
            </MenuContent>
          </Menu>
        )}
      </div>
      <ul className="flex flex-wrap gap-1" aria-label="Keywords">
        {p.include_keywords.slice(0, 8).map((k) => (
          <li key={k}>
            <Badge tone="primary">{k}</Badge>
          </li>
        ))}
        {p.include_keywords.length > 8 && <li className="text-xs text-muted-foreground">+{p.include_keywords.length - 8}</li>}
        {p.exclude_keywords.map((k) => (
          <li key={k}>
            <Badge tone="danger">−{k}</Badge>
          </li>
        ))}
      </ul>
      <p className="text-sm text-muted-foreground">{summary(p)}</p>
      <div className="mt-auto flex items-center justify-between gap-2 border-t border-border pt-3">
        <div className="flex items-center gap-1.5">
          {CHANNELS.filter((c) => p.channels.includes(c.value)).map((c) => (
            <Tooltip key={c.value} content={c.label + (c.note ? ` — ${c.note}` : "")}>
              <span tabIndex={0} className="rounded-md bg-muted p-1 text-muted-foreground">
                <c.icon className="size-3.5" aria-label={c.label} />
              </span>
            </Tooltip>
          ))}
        </div>
        <Link href={`/tenders?tab=live&q=${encodeURIComponent(p.include_keywords.map((k) => (k.includes(" ") ? `"${k}"` : k)).join(" or "))}`} className="text-sm">
          <span className="num font-semibold">{num(p.matches_7d)}</span> <span className="text-muted-foreground">matches in 7 days</span>
        </Link>
      </div>
      {p.last_sent_at && <p className="text-xs text-muted-foreground">Last sent {relative(p.last_sent_at)}</p>}
      <Confirm open={confirm} onOpenChange={setConfirm} title={`Delete “${p.name}”?`} description="The alert stops immediately. Its log is kept." confirmLabel="Delete alert" danger loading={del.isPending} onConfirm={() => del.mutate()} />
    </Card>
  );
}

const STATUS_TONE: Record<string, "success" | "danger" | "neutral" | "warning" | "info"> = { sent: "success", failed: "danger", skipped: "neutral", queued: "info", opened: "success" };

function AlertLog() {
  const [status, setStatus] = useQueryState("status", parseAsString.withDefault(""));
  const [page, setPage] = useQueryState("page", parseAsInteger.withDefault(1));
  const q = useQuery({
    queryKey: ["alerts", "log", status, page],
    queryFn: () => api.get<Page<AlertLogOut>>("/alerts/log", { status, page, page_size: 50 }),
    placeholderData: (p) => p,
  });
  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center gap-2">
        <NativeSelect aria-label="Filter by status" value={status} onChange={(e) => (setStatus(e.target.value || null), setPage(null))} className="w-48">
          <option value="">All statuses</option>
          <option value="sent">Sent</option>
          <option value="failed">Failed</option>
          <option value="skipped">Skipped</option>
          <option value="queued">Queued</option>
        </NativeSelect>
        <span className="text-sm text-muted-foreground">{q.data ? `${num(q.data.total)} entries` : ""}</span>
      </div>
      {q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data ? (
        <TableSkeleton />
      ) : q.data.items.length === 0 ? (
        <EmptyState icon={<BellRing className="size-6" />} title="No alerts sent yet" description="Alert deliveries (e-mail, in-app, WhatsApp) are logged here with their status." />
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full text-sm">
            <caption className="sr-only">Alert log</caption>
            <thead className="bg-muted text-xs text-muted-foreground">
              <tr>
                <th scope="col" className="px-4 py-2 text-left font-medium">Sent</th>
                <th scope="col" className="px-4 py-2 text-left font-medium">Alert</th>
                <th scope="col" className="px-4 py-2 text-left font-medium">Tender / subject</th>
                <th scope="col" className="px-4 py-2 text-left font-medium">Channel</th>
                <th scope="col" className="px-4 py-2 text-left font-medium">Recipients</th>
                <th scope="col" className="px-4 py-2 text-left font-medium">Status</th>
              </tr>
            </thead>
            <tbody>
              {q.data.items.map((l) => (
                <tr key={l.id} className="border-t border-border align-top">
                  <td className="px-4 py-2.5 whitespace-nowrap">{dateTime(l.sent_at)}</td>
                  <td className="px-4 py-2.5">
                    {l.profile_name}
                    {l.kind === "test" && <Badge tone="info" className="ml-1.5">test</Badge>}
                  </td>
                  <td className="max-w-md px-4 py-2.5">
                    {l.tender_id ? (
                      <Link href={`/tenders/${l.tender_id}`} className="line-clamp-2 hover:underline">
                        {l.tender_title}
                      </Link>
                    ) : (
                      <span className="line-clamp-2">{l.subject ?? "—"}</span>
                    )}
                  </td>
                  <td className="px-4 py-2.5 capitalize">{l.channel.replace("_", "-")}</td>
                  <td className="max-w-48 truncate px-4 py-2.5 text-xs text-muted-foreground" title={l.recipients.join(", ")}>
                    {l.recipients.join(", ") || "—"}
                  </td>
                  <td className="px-4 py-2.5">
                    <Tooltip content={l.error ?? l.status}>
                      <span tabIndex={0}>
                        <Badge tone={STATUS_TONE[l.status] ?? "neutral"} className="capitalize">
                          {l.status}
                        </Badge>
                      </span>
                    </Tooltip>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {q.data.total > q.data.page_size && (
            <div className="flex items-center justify-end gap-2 border-t border-border px-4 py-2">
              <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                Previous
              </Button>
              <span className="text-xs text-muted-foreground">
                Page {page} of {Math.ceil(q.data.total / q.data.page_size)}
              </span>
              <Button variant="secondary" size="sm" disabled={page * q.data.page_size >= q.data.total} onClick={() => setPage(page + 1)}>
                Next
              </Button>
            </div>
          )}
        </Card>
      )}
    </div>
  );
}

function AlertsInner() {
  const [tab, setTab] = useQueryState("tab", parseAsString.withDefault("profiles"));
  const [search, setSearch] = useState("");
  const canEdit = useCanEdit();
  const q = useQuery({ queryKey: ["alerts", "profiles"], queryFn: () => api.get<ProfileOut[]>("/alerts/profiles") });
  const list = (q.data ?? []).filter((p) => !search || (p.name + p.include_keywords.join(" ")).toLowerCase().includes(search.toLowerCase()));
  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title="My Alerts"
        description="Keyword profiles that e-mail you matching tenders. WhatsApp is optional and never delays e-mail or in-app alerts."
        actions={
          canEdit && (
            <Button asChild variant="primary">
              <Link href="/alerts/new">
                <Plus /> New alert
              </Link>
            </Button>
          )
        }
      />
      <Tabs value={tab} onValueChange={(v) => setTab(v === "profiles" ? null : v)}>
        <TabsList aria-label="Alerts sections">
          <TabsTrigger value="profiles">Profiles{q.data ? ` (${q.data.length})` : ""}</TabsTrigger>
          <TabsTrigger value="log">Alert log</TabsTrigger>
        </TabsList>
        <TabsContent value="profiles">
          <div className="mb-4 flex max-w-sm items-center gap-2">
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
              <input
                data-page-search
                className="h-9 w-full rounded-[var(--radius-input)] border border-input bg-card pl-8 pr-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
                placeholder="Search alerts"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                aria-label="Search alerts"
              />
            </div>
          </div>
          {q.isError ? (
            <ErrorState error={q.error} onRetry={() => q.refetch()} />
          ) : !q.data ? (
            <CardsSkeleton count={4} />
          ) : list.length === 0 ? (
            <EmptyState
              icon={<BellRing className="size-6" />}
              title={search ? "No alerts match" : "No alerts yet"}
              description="Create a keyword profile and get matching tenders by e-mail — instantly or as a daily digest."
              action={
                canEdit && (
                  <Button asChild variant="primary">
                    <Link href="/alerts/new">
                      <Plus /> Create your first alert
                    </Link>
                  </Button>
                )
              }
            />
          ) : (
            <div className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
              {list.map((p) => (
                <ProfileCard key={p.id} p={p} />
              ))}
            </div>
          )}
        </TabsContent>
        <TabsContent value="log">
          <AlertLog />
        </TabsContent>
      </Tabs>
    </div>
  );
}

export default function AlertsPage() {
  return (
    <Suspense>
      <AlertsInner />
    </Suspense>
  );
}
