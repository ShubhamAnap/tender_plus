"use client";

import type { Page, ParsedRow, ParseOut, QueueItemOut } from "@tenderpulse/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, ClipboardPaste, ExternalLink, FileUp, Inbox, Plus, ShieldAlert, SkipForward, Trash2 } from "lucide-react";
import Link from "next/link";
import { parseAsString, useQueryStates } from "nuqs";
import { Suspense, useState } from "react";
import { toast } from "sonner";
import { DemoBadge, PortalChip } from "@/components/tenders/chips";
import { Button } from "@/components/ui/button";
import { Field, Input, NativeSelect, Textarea } from "@/components/ui/input";
import { Confirm, Dialog, DialogContent, DialogFooter } from "@/components/ui/overlays";
import { Badge, Card, Checkbox, Segmented, Tooltip } from "@/components/ui/primitives";
import { EmptyState, ErrorState, PageHeader, TableSkeleton } from "@/components/ui/states";
import { api } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { dateOnly, dateTime, inrShort, relative } from "@/lib/format";
import { errMsg, useLookups } from "@/lib/hooks";
import { cn } from "@/lib/utils";

function CaptureDialog({ item, onClose }: { item: QueueItemOut | null; onClose: () => void }) {
  const qc = useQueryClient();
  const [mode, setMode] = useState<"upload" | "paste">("upload");
  const [html, setHtml] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [parsed, setParsed] = useState<ParseOut | null>(null);
  const [rows, setRows] = useState<ParsedRow[]>([]);
  const [awarded, setAwarded] = useState("");
  const reset = () => {
    setParsed(null);
    setRows([]);
    setHtml("");
    setFile(null);
    setAwarded("");
  };
  const parse = useMutation({
    mutationFn: async () => {
      const fd = new FormData();
      if (mode === "upload" && file) fd.append("file", file);
      else fd.append("html", html);
      return api.post<ParseOut>(`/results-queue/${item!.id}/parse`, fd);
    },
    onSuccess: (r) => {
      setParsed(r);
      setRows(r.rows);
      if (!r.rows.length) toast.warning("No result table found in that page");
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const capture = useMutation({
    mutationFn: () => api.post(`/results-queue/${item!.id}/capture`, { rows, awarded_value: awarded ? Number(awarded) : null, html: mode === "paste" ? html : null }),
    onSuccess: () => {
      toast.success("Result saved", { description: `${rows.length} bidders recorded for this tender` });
      qc.invalidateQueries({ queryKey: ["queue"] });
      qc.invalidateQueries({ queryKey: ["lookups"] });
      qc.invalidateQueries({ queryKey: ["results"] });
      reset();
      onClose();
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const upd = (i: number, p: Partial<ParsedRow>) => setRows(rows.map((r, j) => (j === i ? { ...r, ...p } : r)));

  return (
    <Dialog open={!!item} onOpenChange={(o) => !o && (reset(), onClose())}>
      <DialogContent title="Capture result" description={item?.tender.title} className="sm:max-w-4xl">
        {!parsed ? (
          <div className="flex flex-col gap-4">
            <ol className="list-decimal space-y-1 pl-5 text-sm text-muted-foreground">
              <li>
                Open the{" "}
                <a href={item?.url} target="_blank" rel="noreferrer" className="font-medium text-primary-text underline">
                  result page on the portal
                </a>{" "}
                and solve the CAPTCHA / log in yourself.
              </li>
              <li>Save the page (Ctrl + S, “Web page, HTML only”) or copy its HTML.</li>
              <li>Upload or paste it here — we read the bidder table, you check it, then confirm.</li>
            </ol>
            <Segmented
              label="Input method"
              value={mode}
              onChange={setMode}
              options={[
                { value: "upload", label: "Upload saved page", icon: <FileUp className="size-3.5" /> },
                { value: "paste", label: "Paste HTML", icon: <ClipboardPaste className="size-3.5" /> },
              ]}
            />
            {mode === "upload" ? (
              <label className="flex cursor-pointer flex-col items-center justify-center gap-2 rounded-[var(--radius-card)] border-2 border-dashed border-border p-8 text-center hover:border-primary">
                <FileUp className="size-6 text-muted-foreground" aria-hidden />
                <span className="text-sm font-medium">{file ? file.name : "Choose an .html / .htm file (max 5 MB)"}</span>
                <input type="file" accept=".html,.htm,text/html" className="sr-only" onChange={(e) => setFile(e.target.files?.[0] ?? null)} aria-label="Saved result page" />
              </label>
            ) : (
              <Textarea rows={10} value={html} onChange={(e) => setHtml(e.target.value)} placeholder="<html>… paste the page source here …</html>" aria-label="Result page HTML" className="font-mono text-xs" />
            )}
            <p className="text-xs text-muted-foreground">
              No result page handy?{" "}
              <a href="/samples/aoc-sample.html" target="_blank" className="font-medium text-primary-text underline" download>
                Download a sample AOC page
              </a>{" "}
              and upload it.
            </p>
            <DialogFooter>
              <Button variant="ghost" onClick={onClose}>
                Cancel
              </Button>
              <Button variant="primary" onClick={() => parse.mutate()} loading={parse.isPending} disabled={mode === "upload" ? !file : html.trim().length < 20}>
                Parse page
              </Button>
            </DialogFooter>
          </div>
        ) : (
          <div className="flex flex-col gap-4">
            {parsed.warnings.length > 0 && (
              <ul className="rounded-[var(--radius-input)] bg-warning-soft p-3 text-sm text-warning-text">
                {parsed.warnings.map((w) => (
                  <li key={w} className="flex gap-2">
                    <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden /> {w}
                  </li>
                ))}
              </ul>
            )}
            <div className="max-h-[50vh] overflow-auto rounded-[var(--radius-input)] border border-border">
              <table className="w-full text-sm">
                <caption className="sr-only">Parsed bidders — check before saving</caption>
                <thead className="sticky top-0 bg-muted text-xs text-muted-foreground">
                  <tr>
                    <th scope="col" className="w-16 px-2 py-2 text-left font-medium">Rank</th>
                    <th scope="col" className="px-2 py-2 text-left font-medium">Bidder (as on page)</th>
                    <th scope="col" className="px-2 py-2 text-left font-medium">Matched to</th>
                    <th scope="col" className="w-36 px-2 py-2 text-left font-medium">Price ₹</th>
                    <th scope="col" className="w-36 px-2 py-2 text-left font-medium">Technical</th>
                    <th scope="col" className="w-8 px-2 py-2" />
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r, i) => (
                    <tr key={i} className="border-t border-border">
                      <td className="px-2 py-1.5">
                        <Input aria-label={`Rank row ${i + 1}`} className="h-8" inputMode="numeric" value={r.rank ?? ""} onChange={(e) => upd(i, { rank: e.target.value ? Number(e.target.value) : null })} />
                      </td>
                      <td className="px-2 py-1.5">
                        <Input aria-label={`Bidder row ${i + 1}`} className="h-8" value={r.bidder_name} onChange={(e) => upd(i, { bidder_name: e.target.value, matched_bidder_id: null, matched_bidder_name: null })} />
                      </td>
                      <td className="px-2 py-1.5 text-xs">
                        {r.matched_bidder_name ? (
                          <span className="flex items-center gap-1 text-success-text">
                            <CheckCircle2 className="size-3.5" aria-hidden /> {r.matched_bidder_name}
                          </span>
                        ) : (
                          <Badge tone="info">New competitor</Badge>
                        )}
                      </td>
                      <td className="px-2 py-1.5">
                        <Input aria-label={`Price row ${i + 1}`} className="num h-8" inputMode="numeric" value={r.quoted_price ?? ""} onChange={(e) => upd(i, { quoted_price: e.target.value ? Number(e.target.value.replace(/[^\d.]/g, "")) : null })} />
                      </td>
                      <td className="px-2 py-1.5">
                        <NativeSelect aria-label={`Technical status row ${i + 1}`} className="h-8" value={r.technical_status} onChange={(e) => upd(i, { technical_status: e.target.value })}>
                          <option value="qualified">Qualified</option>
                          <option value="disqualified">Disqualified</option>
                          <option value="unknown">Unknown</option>
                        </NativeSelect>
                      </td>
                      <td className="px-2 py-1.5">
                        <Button variant="ghost" size="icon-sm" aria-label={`Remove row ${i + 1}`} onClick={() => setRows(rows.filter((_, j) => j !== i))}>
                          <Trash2 />
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Button
              variant="link"
              size="sm"
              className="self-start"
              onClick={() => setRows([...rows, { rank: rows.length + 1, bidder_name: "", quoted_price: null, technical_status: "qualified", matched_bidder_id: null, matched_bidder_name: null }])}
            >
              <Plus /> Add row
            </Button>
            <Field label="Awarded value (₹, optional)" htmlFor="awv" className="sm:w-64">
              <Input id="awv" inputMode="numeric" value={awarded} onChange={(e) => setAwarded(e.target.value.replace(/[^\d.]/g, ""))} />
            </Field>
            <DialogFooter>
              <Button variant="ghost" onClick={reset}>
                Start over
              </Button>
              <Button variant="primary" onClick={() => capture.mutate()} loading={capture.isPending} disabled={!rows.length || rows.some((r) => !r.bidder_name.trim())}>
                Confirm & save {rows.length} bidders
              </Button>
            </DialogFooter>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

function QueueInner() {
  const qc = useQueryClient();
  const canEdit = useCanEdit();
  const lookups = useLookups();
  const [f, set] = useQueryStates({ status: parseAsString.withDefault("pending"), assigned_to: parseAsString }, { history: "replace" });
  const [selected, setSelected] = useState<string[]>([]);
  const [capture, setCapture] = useState<QueueItemOut | null>(null);
  const [confirmBulk, setConfirmBulk] = useState(false);
  const q = useQuery({
    queryKey: ["queue", f],
    queryFn: () => api.get<Page<QueueItemOut>>("/results-queue", { status: f.status, assigned_to: f.assigned_to, page_size: 200 }),
  });
  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["queue"] });
    qc.invalidateQueries({ queryKey: ["lookups"] });
  };
  const skip = useMutation({
    mutationFn: (id: string) => api.post(`/results-queue/${id}/skip`),
    onSuccess: () => (toast.success("Skipped"), invalidate()),
    onError: (e) => toast.error(errMsg(e)),
  });
  const bulk = useMutation({
    mutationFn: () => api.post("/results-queue/bulk-skip", { ids: selected }),
    onSuccess: () => {
      toast.success(`Skipped ${selected.length} items`);
      setSelected([]);
      setConfirmBulk(false);
      invalidate();
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const assign = useMutation({
    mutationFn: ({ id, user }: { id: string; user: string | null }) => api.patch(`/results-queue/${id}`, { assigned_to: user }),
    onSuccess: () => (toast.success("Assigned"), invalidate()),
    onError: (e) => toast.error(errMsg(e)),
  });
  const items = q.data?.items ?? [];
  const pendingIds = items.filter((i) => i.status === "pending").map((i) => i.id);

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="Results Queue"
        description="Result pages behind a CAPTCHA or login. We never solve CAPTCHAs automatically — a person opens the page, saves it, and uploads it here."
      />
      <div className="flex flex-wrap items-center gap-2">
        <Segmented
          label="Status"
          value={f.status}
          onChange={(v) => (setSelected([]), set({ status: v === "pending" ? null : v }))}
          options={[
            { value: "pending", label: "Pending" },
            { value: "captured", label: "Captured" },
            { value: "skipped", label: "Skipped" },
            { value: "all", label: "All" },
          ]}
        />
        <NativeSelect aria-label="Assigned to" value={f.assigned_to ?? ""} onChange={(e) => set({ assigned_to: e.target.value || null })} className="w-52">
          <option value="">Anyone</option>
          {lookups.data?.users.map((u) => (
            <option key={u.id} value={u.id}>
              {u.name}
            </option>
          ))}
        </NativeSelect>
        {canEdit && selected.length > 0 && (
          <Button variant="secondary" onClick={() => setConfirmBulk(true)}>
            <SkipForward /> Skip {selected.length} selected
          </Button>
        )}
      </div>

      {q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data ? (
        <TableSkeleton rows={8} cols={6} />
      ) : items.length === 0 ? (
        <EmptyState icon={<Inbox className="size-6" />} title={f.status === "pending" ? "Queue is clear" : "Nothing here"} description="Tenders whose results need a human (CAPTCHA/login) land here after bid opening." />
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full min-w-[960px] text-sm">
            <caption className="sr-only">Results queue</caption>
            <thead className="bg-muted text-xs text-muted-foreground">
              <tr>
                <th scope="col" className="w-10 px-3 py-2">
                  {canEdit && pendingIds.length > 0 && (
                    <Checkbox
                      aria-label="Select all pending"
                      checked={selected.length === pendingIds.length ? true : selected.length ? "indeterminate" : false}
                      onCheckedChange={(c) => setSelected(c === true ? pendingIds : [])}
                    />
                  )}
                </th>
                <th scope="col" className="px-3 py-2 text-left font-medium">Tender</th>
                <th scope="col" className="px-3 py-2 text-left font-medium">Portal</th>
                <th scope="col" className="px-3 py-2 text-left font-medium">Why</th>
                <th scope="col" className="px-3 py-2 text-left font-medium">Closed</th>
                <th scope="col" className="px-3 py-2 text-left font-medium">Assigned to</th>
                <th scope="col" className="px-3 py-2 text-right font-medium">Actions</th>
              </tr>
            </thead>
            <tbody>
              {items.map((it) => (
                <tr key={it.id} className={cn("border-t border-border align-top", selected.includes(it.id) && "bg-primary-soft/40")}>
                  <td className="px-3 py-2.5">
                    {canEdit && it.status === "pending" && (
                      <Checkbox
                        aria-label={`Select ${it.tender.title}`}
                        checked={selected.includes(it.id)}
                        onCheckedChange={(c) => setSelected(c ? [...selected, it.id] : selected.filter((x) => x !== it.id))}
                      />
                    )}
                  </td>
                  <td className="max-w-80 px-3 py-2.5">
                    <Link href={`/tenders/${it.tender.id}?tab=results`} className="line-clamp-2 font-medium hover:underline">
                      {it.tender.title}
                    </Link>
                    <p className="truncate text-xs text-muted-foreground">
                      {it.tender.buyer?.name} · {inrShort(it.tender.tender_value)} <DemoBadge show={it.is_demo} />
                    </p>
                  </td>
                  <td className="px-3 py-2.5">
                    <PortalChip name={it.tender.portal.name} family={it.tender.portal.family} />
                  </td>
                  <td className="px-3 py-2.5">
                    <Badge tone="warning" className="gap-1 capitalize">
                      <ShieldAlert className="size-3" /> {it.reason}
                    </Badge>
                    {it.status !== "pending" && (
                      <Badge tone={it.status === "captured" ? "success" : "neutral"} className="mt-1 ml-1 capitalize">
                        {it.status}
                      </Badge>
                    )}
                  </td>
                  <td className="px-3 py-2.5">
                    <span className="text-sm whitespace-nowrap" title={dateTime(it.tender.bid_end_at)}>{dateOnly(it.tender.bid_end_at)}</span>
                  </td>
                  <td className="px-3 py-2.5">
                    {canEdit && it.status === "pending" ? (
                      <NativeSelect
                        aria-label={`Assign ${it.tender.title}`}
                        className="h-8 w-36 text-xs"
                        value={it.assignee?.id ?? ""}
                        onChange={(e) => assign.mutate({ id: it.id, user: e.target.value || null })}
                      >
                        <option value="">Unassigned</option>
                        {lookups.data?.users.map((u) => (
                          <option key={u.id} value={u.id}>
                            {u.name}
                          </option>
                        ))}
                      </NativeSelect>
                    ) : (
                      <span className="text-xs">{it.assignee?.name ?? "—"}</span>
                    )}
                    {it.captured_at && <p className="mt-1 text-xs text-muted-foreground">captured {relative(it.captured_at)}</p>}
                  </td>
                  <td className="px-3 py-2.5">
                    <div className="flex justify-end gap-1.5">
                      <Tooltip content="Open the result page on the portal (new tab)">
                        <Button asChild variant="ghost" size="sm">
                          <a href={it.url} target="_blank" rel="noreferrer" className="whitespace-nowrap">
                            Portal <ExternalLink />
                          </a>
                        </Button>
                      </Tooltip>
                      {canEdit && it.status === "pending" && (
                        <>
                          <Button size="sm" variant="primary" onClick={() => setCapture(it)}>
                            <FileUp /> Capture
                          </Button>
                          <Button size="sm" variant="ghost" onClick={() => skip.mutate(it.id)} aria-label={`Skip ${it.tender.title}`}>
                            <SkipForward />
                          </Button>
                        </>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
      <CaptureDialog item={capture} onClose={() => setCapture(null)} />
      <Confirm
        open={confirmBulk}
        onOpenChange={setConfirmBulk}
        title={`Skip ${selected.length} items?`}
        description="Skipped tenders won't have results recorded. You can still add results manually from the tender page."
        confirmLabel="Skip all"
        loading={bulk.isPending}
        onConfirm={() => bulk.mutate()}
      />
    </div>
  );
}

export default function ResultsQueuePage() {
  return (
    <Suspense>
      <QueueInner />
    </Suspense>
  );
}
