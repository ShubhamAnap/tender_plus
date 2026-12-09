"use client";

import type { TrackingCard } from "@tenderpulse/api-client";
import {
  DndContext,
  type DragEndEvent,
  DragOverlay,
  type DragStartEvent,
  KeyboardSensor,
  PointerSensor,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
} from "@dnd-kit/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BookmarkCheck, Download, FileSpreadsheet, Files, KanbanSquare, List, Trash2 } from "lucide-react";
import Link from "next/link";
import { parseAsString, parseAsStringLiteral, useQueryState } from "nuqs";
import { Suspense, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { DeadlineChip, DemoBadge, StageBadge } from "@/components/tenders/chips";
import { Button } from "@/components/ui/button";
import { Field, Input, NativeSelect, Textarea } from "@/components/ui/input";
import { Confirm, Menu, MenuContent, MenuItem, MenuTrigger, Sheet } from "@/components/ui/overlays";
import { Avatar, Checkbox, Segmented, Tooltip } from "@/components/ui/primitives";
import { EmptyState, ErrorState, PageHeader, TableSkeleton } from "@/components/ui/states";
import { api, download } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { inr, inrShort, STAGE_LABELS } from "@/lib/format";
import { errMsg, useLookups } from "@/lib/hooks";
import { cn } from "@/lib/utils";

const COLUMNS = ["identified", "reviewing", "go", "no_go", "preparing", "submitted", "tech_eval", "fin_eval", "won", "lost"] as const;
const COL_ACCENT: Record<string, string> = {
  identified: "border-t-muted-foreground",
  reviewing: "border-t-info",
  go: "border-t-primary",
  no_go: "border-t-muted-foreground",
  preparing: "border-t-warning",
  submitted: "border-t-primary",
  tech_eval: "border-t-info",
  fin_eval: "border-t-info",
  won: "border-t-success",
  lost: "border-t-danger",
};

type Checklist = { key: string; label: string; done: boolean }[];

function progress(c: TrackingCard) {
  const list = c.checklist as Checklist;
  return { done: list.filter((x) => x.done).length, total: list.length };
}

function CardBody({ c, dragging }: { c: TrackingCard; dragging?: boolean }) {
  const p = progress(c);
  return (
    <div className={cn("rounded-[var(--radius-input)] border border-border bg-card p-3 text-left shadow-xs", dragging && "rotate-2 shadow-lg ring-2 ring-primary")}>
      <p className="line-clamp-2 text-sm font-medium">{c.tender.title}</p>
      <p className="mt-0.5 truncate text-xs text-muted-foreground">{c.tender.buyer?.name ?? "—"}</p>
      <div className="mt-2 flex items-center gap-2">
        <DeadlineChip iso={c.tender.bid_end_at} status={c.tender.status} />
        <span className="num text-xs font-medium">{inrShort(c.tender.tender_value)}</span>
        <DemoBadge show={c.tender.is_demo} />
      </div>
      <div className="mt-2.5 flex items-center gap-2">
        <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-muted" role="progressbar" aria-valuenow={p.done} aria-valuemin={0} aria-valuemax={p.total} aria-label="Checklist progress">
          <div className="h-full rounded-full bg-primary" style={{ width: `${p.total ? (p.done / p.total) * 100 : 0}%` }} />
        </div>
        <span className="num text-[11px] text-muted-foreground">
          {p.done}/{p.total}
        </span>
        {c.owner ? (
          <Tooltip content={c.owner.name}>
            <span tabIndex={0}>
              <Avatar name={c.owner.name} className="size-6 text-[10px]" />
            </span>
          </Tooltip>
        ) : (
          <span className="size-6 rounded-full border border-dashed border-border" aria-label="No owner" />
        )}
      </div>
    </div>
  );
}

function DraggableCard({ c, onOpen, disabled }: { c: TrackingCard; onOpen: () => void; disabled: boolean }) {
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({ id: c.id, data: { stage: c.stage }, disabled });
  return (
    <li ref={setNodeRef} className={cn("touch-none", isDragging && "opacity-40")}>
      <button
        type="button"
        {...attributes}
        {...listeners}
        onClick={onOpen}
        className="block w-full rounded-[var(--radius-input)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        aria-label={`${c.tender.title}. Stage ${STAGE_LABELS[c.stage]}. Press space to pick up and arrow keys to move, or Enter to open.`}
      >
        <CardBody c={c} />
      </button>
    </li>
  );
}

function Column({ stage, cards, onOpen, canEdit }: { stage: string; cards: TrackingCard[]; onOpen: (c: TrackingCard) => void; canEdit: boolean }) {
  const { setNodeRef, isOver } = useDroppable({ id: stage });
  const total = cards.reduce((s, c) => s + (c.tender.tender_value ?? 0), 0);
  return (
    <section
      ref={setNodeRef}
      aria-label={`${STAGE_LABELS[stage]} — ${cards.length} bids`}
      className={cn("flex w-72 shrink-0 flex-col rounded-[var(--radius-card)] border border-t-4 border-border bg-muted/50", COL_ACCENT[stage], isOver && "bg-primary-soft/60 ring-2 ring-primary")}
    >
      <header className="flex items-baseline justify-between px-3 pt-2.5 pb-2">
        <h2 className="text-sm font-semibold">
          {STAGE_LABELS[stage]} <span className="num font-normal text-muted-foreground">{cards.length}</span>
        </h2>
        <span className="num text-xs text-muted-foreground">{total ? inrShort(total) : ""}</span>
      </header>
      <ul className="flex min-h-24 flex-1 flex-col gap-2 overflow-y-auto px-2 pb-2">
        {cards.map((c) => (
          <DraggableCard key={c.id} c={c} onOpen={() => onOpen(c)} disabled={!canEdit} />
        ))}
        {!cards.length && <li className="rounded-[var(--radius-input)] border border-dashed border-border p-4 text-center text-xs text-muted-foreground">Drop here</li>}
      </ul>
    </section>
  );
}

function CardSheet({ card, onClose }: { card: TrackingCard | null; onClose: () => void }) {
  const qc = useQueryClient();
  const lookups = useLookups();
  const canEdit = useCanEdit();
  const [form, setForm] = useState({ owner: "", quote: "", reason: "", notes: "", stage: "", checklist: [] as Checklist, days: [] as number[] });
  const [confirm, setConfirm] = useState(false);
  useEffect(() => {
    if (card)
      setForm({
        owner: card.owner?.id ?? "",
        quote: card.our_quote?.toString() ?? "",
        reason: card.decision_reason ?? "",
        notes: card.notes ?? "",
        stage: card.stage,
        checklist: (card.checklist as Checklist).map((x) => ({ ...x })),
        days: ((card.reminders as { days_before?: number[] }).days_before ?? [7, 3, 1]).slice(),
      });
  }, [card]);
  const save = useMutation({
    mutationFn: () =>
      api.patch(`/tracking/${card!.id}`, {
        stage: form.stage,
        owner_user_id: form.owner || null,
        our_quote: form.quote ? Number(form.quote) : null,
        decision_reason: form.reason || null,
        notes: form.notes || null,
        checklist: form.checklist,
        reminders: { ...(card!.reminders as object), days_before: form.days.sort((a, b) => b - a) },
      }),
    onSuccess: () => {
      toast.success("Bid updated");
      qc.invalidateQueries({ queryKey: ["tracking"] });
      onClose();
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const del = useMutation({
    mutationFn: () => api.del(`/tracking/${card!.id}`),
    onSuccess: () => {
      toast.success("Removed from Bid Tracker");
      qc.invalidateQueries({ queryKey: ["tracking"] });
      qc.invalidateQueries({ queryKey: ["tenders"] });
      setConfirm(false);
      onClose();
    },
  });
  const needsReason = ["no_go", "lost"].includes(form.stage);
  return (
    <Sheet
      open={!!card}
      onOpenChange={(o) => !o && onClose()}
      title={card?.tender.title ?? ""}
      description={card ? `${card.tender.buyer?.name ?? ""} · ${inr(card.tender.tender_value)}` : undefined}
      className="sm:max-w-lg"
      footer={
        canEdit && (
          <div className="flex w-full items-center gap-2">
            <Button variant="ghost" className="text-danger-text" onClick={() => setConfirm(true)}>
              <Trash2 /> Untrack
            </Button>
            <Button asChild variant="secondary" className="ml-auto">
              <Link href={`/tenders/${card?.tender_id}`}>Open tender</Link>
            </Button>
            <Button variant="primary" onClick={() => save.mutate()} loading={save.isPending}>
              Save
            </Button>
          </div>
        )
      }
    >
      {card && (
        <fieldset disabled={!canEdit} className="flex flex-col gap-4">
          <div className="flex items-center gap-2">
            <DeadlineChip iso={card.tender.bid_end_at} status={card.tender.status} />
            <StageBadge stage={card.stage} />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Stage" htmlFor="st">
              <NativeSelect id="st" value={form.stage} onChange={(e) => setForm({ ...form, stage: e.target.value })}>
                {Object.entries(STAGE_LABELS).map(([k, l]) => (
                  <option key={k} value={k}>
                    {l}
                  </option>
                ))}
              </NativeSelect>
            </Field>
            <Field label="Owner" htmlFor="ow">
              <NativeSelect id="ow" value={form.owner} onChange={(e) => setForm({ ...form, owner: e.target.value })}>
                <option value="">Unassigned</option>
                {lookups.data?.users.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.name}
                  </option>
                ))}
              </NativeSelect>
            </Field>
          </div>
          <Field label="Our quote (₹)" htmlFor="q" hint={form.quote ? inr(Number(form.quote)) : undefined}>
            <Input id="q" inputMode="numeric" value={form.quote} onChange={(e) => setForm({ ...form, quote: e.target.value.replace(/[^\d.]/g, "") })} />
          </Field>
          <fieldset>
            <legend className="mb-2 text-sm font-medium">Checklist</legend>
            <ul className="flex flex-col gap-2">
              {form.checklist.map((x, i) => (
                <li key={x.key}>
                  <label className="flex items-center gap-2 text-sm">
                    <Checkbox checked={x.done} onCheckedChange={(c) => setForm({ ...form, checklist: form.checklist.map((y, j) => (j === i ? { ...y, done: c === true } : y)) })} />
                    <span className={cn(x.done && "text-muted-foreground line-through")}>{x.label}</span>
                  </label>
                </li>
              ))}
            </ul>
          </fieldset>
          <fieldset>
            <legend className="mb-2 text-sm font-medium">Deadline reminders</legend>
            <div className="flex gap-4">
              {[7, 3, 1].map((d) => (
                <label key={d} className="flex items-center gap-2 text-sm">
                  <Checkbox checked={form.days.includes(d)} onCheckedChange={(c) => setForm({ ...form, days: c ? [...form.days, d] : form.days.filter((x) => x !== d) })} />
                  {d} day{d > 1 ? "s" : ""} before
                </label>
              ))}
            </div>
          </fieldset>
          <Field label={needsReason ? "Decision / loss reason (required for analytics)" : "Decision reason"} htmlFor="dr">
            <Input id="dr" value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} placeholder={needsReason ? "e.g. Price — L1 was 6% lower" : ""} />
          </Field>
          <Field label="Notes" htmlFor="nt">
            <Textarea id="nt" rows={4} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />
          </Field>
        </fieldset>
      )}
      <Confirm open={confirm} onOpenChange={setConfirm} title="Remove from Bid Tracker?" description="The checklist, quote and notes for this bid are deleted. The tender itself stays." confirmLabel="Untrack" danger loading={del.isPending} onConfirm={() => del.mutate()} />
    </Sheet>
  );
}

function TrackerInner() {
  const qc = useQueryClient();
  const canEdit = useCanEdit();
  const lookups = useLookups();
  const [view, setView] = useQueryState("view", parseAsStringLiteral(["board", "list"] as const).withDefault("board"));
  const [owner, setOwner] = useQueryState("owner", parseAsString.withDefault(""));
  const [open, setOpen] = useState<TrackingCard | null>(null);
  const [active, setActive] = useState<TrackingCard | null>(null);
  const [exporting, setExporting] = useState(false);
  const key = ["tracking", owner];
  const q = useQuery({ queryKey: key, queryFn: () => api.get<TrackingCard[]>("/tracking", { owner }) });
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 6 } }), useSensor(KeyboardSensor));

  const byStage = useMemo(() => {
    const m: Record<string, TrackingCard[]> = Object.fromEntries(COLUMNS.map((c) => [c, []]));
    (q.data ?? []).forEach((c) => (m[c.stage] ??= []).push(c));
    Object.values(m).forEach((l) => l.sort((a, b) => a.position - b.position));
    return m;
  }, [q.data]);

  const move = useMutation({
    mutationFn: ({ id, stage, position }: { id: string; stage: string; position: number }) => api.patch(`/tracking/${id}`, { stage, position }),
    onMutate: async ({ id, stage, position }) => {
      await qc.cancelQueries({ queryKey: key });
      const prev = qc.getQueryData<TrackingCard[]>(key);
      qc.setQueryData<TrackingCard[]>(key, (old) => old?.map((c) => (c.id === id ? { ...c, stage, position } : c)));
      return { prev };
    },
    onError: (e, _v, ctx) => {
      if (ctx?.prev) qc.setQueryData(key, ctx.prev);
      toast.error(errMsg(e));
    },
    onSuccess: (_r, v) => {
      toast.success(`Moved to ${STAGE_LABELS[v.stage]}`);
      qc.invalidateQueries({ queryKey: ["overview"] });
    },
    onSettled: () => qc.invalidateQueries({ queryKey: ["tracking"] }),
  });

  function onDragStart(e: DragStartEvent) {
    setActive(q.data?.find((c) => c.id === e.active.id) ?? null);
  }
  function onDragEnd(e: DragEndEvent) {
    setActive(null);
    const to = e.over?.id as string | undefined;
    const card = q.data?.find((c) => c.id === e.active.id);
    if (!to || !card || card.stage === to) return;
    const last = byStage[to]?.at(-1)?.position ?? 0;
    move.mutate({ id: card.id, stage: to, position: last + 1 });
  }

  async function mis(kind: "xlsx" | "pdf") {
    setExporting(true);
    try {
      const name = await download(`/reports/mis.${kind}`);
      toast.success("MIS report downloaded", { description: name });
    } catch (e) {
      toast.error(errMsg(e));
    } finally {
      setExporting(false);
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="Bid Tracker"
        description="Drag bids between stages. Deadline reminders go out 7, 3 and 1 day before closing."
        actions={
          <Menu>
            <MenuTrigger asChild>
              <Button variant="secondary" loading={exporting}>
                <Download /> MIS report
              </Button>
            </MenuTrigger>
            <MenuContent>
              <MenuItem onSelect={() => mis("xlsx")}>
                <FileSpreadsheet /> Excel (.xlsx)
              </MenuItem>
              <MenuItem onSelect={() => mis("pdf")}>
                <Files /> PDF
              </MenuItem>
            </MenuContent>
          </Menu>
        }
      />
      <div className="flex flex-wrap items-center gap-2">
        <Segmented
          label="View"
          value={view}
          onChange={(v) => setView(v === "board" ? null : v)}
          options={[
            { value: "board", label: "Board", icon: <KanbanSquare className="size-3.5" /> },
            { value: "list", label: "List", icon: <List className="size-3.5" /> },
          ]}
        />
        <NativeSelect aria-label="Filter by owner" value={owner} onChange={(e) => setOwner(e.target.value || null)} className="w-52">
          <option value="">All owners</option>
          {lookups.data?.users.map((u) => (
            <option key={u.id} value={u.id}>
              {u.name}
            </option>
          ))}
        </NativeSelect>
        <span className="text-sm text-muted-foreground">{q.data ? `${q.data.length} bids` : ""}</span>
      </div>

      {q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !q.data ? (
        <TableSkeleton rows={6} cols={5} />
      ) : q.data.length === 0 ? (
        <EmptyState
          icon={<BookmarkCheck className="size-6" />}
          title="No tracked bids"
          description="Track a tender from the Explorer (press t on a row) to start a bid here."
          action={
            <Button asChild variant="primary">
              <Link href="/tenders">Browse tenders</Link>
            </Button>
          }
        />
      ) : view === "board" ? (
        <DndContext sensors={sensors} onDragStart={onDragStart} onDragEnd={onDragEnd} onDragCancel={() => setActive(null)}>
          <div className="-mx-4 flex h-[calc(100dvh-14rem)] min-h-[28rem] gap-3 overflow-x-auto px-4 pb-2 md:-mx-6 md:px-6">
            {COLUMNS.map((s) => (
              <Column key={s} stage={s} cards={byStage[s]} onOpen={setOpen} canEdit={canEdit} />
            ))}
          </div>
          <DragOverlay>{active ? <div className="w-68"><CardBody c={active} dragging /></div> : null}</DragOverlay>
        </DndContext>
      ) : (
        <div className="overflow-x-auto rounded-[var(--radius-card)] border border-border bg-card">
          <table className="w-full text-sm">
            <caption className="sr-only">Tracked bids</caption>
            <thead className="bg-muted text-xs text-muted-foreground">
              <tr>
                <th scope="col" className="px-4 py-2 text-left font-medium">Tender</th>
                <th scope="col" className="px-4 py-2 text-left font-medium">Stage</th>
                <th scope="col" className="px-4 py-2 text-left font-medium">Deadline</th>
                <th scope="col" className="px-4 py-2 text-right font-medium">Value</th>
                <th scope="col" className="px-4 py-2 text-right font-medium">Our quote</th>
                <th scope="col" className="px-4 py-2 text-left font-medium">Checklist</th>
                <th scope="col" className="px-4 py-2 text-left font-medium">Owner</th>
              </tr>
            </thead>
            <tbody>
              {[...q.data]
                .sort((a, b) => {
                  // upcoming deadlines first (soonest first), then past ones (most recent first)
                  const now = Date.now();
                  const ta = a.tender.bid_end_at ? new Date(a.tender.bid_end_at).getTime() : Infinity;
                  const tb = b.tender.bid_end_at ? new Date(b.tender.bid_end_at).getTime() : Infinity;
                  const fa = ta >= now, fb = tb >= now;
                  if (fa !== fb) return fa ? -1 : 1;
                  return fa ? ta - tb : tb - ta;
                })
                .map((c) => {
                  const p = progress(c);
                  return (
                    <tr key={c.id} className="cursor-pointer border-t border-border hover:bg-muted/60" onClick={() => setOpen(c)}>
                      <td className="max-w-md px-4 py-2.5">
                        <button type="button" className="line-clamp-2 text-left font-medium hover:underline" onClick={() => setOpen(c)}>
                          {c.tender.title}
                        </button>
                        <p className="truncate text-xs text-muted-foreground">{c.tender.buyer?.name}</p>
                      </td>
                      <td className="px-4 py-2.5">
                        <StageBadge stage={c.stage} />
                      </td>
                      <td className="px-4 py-2.5">
                        <DeadlineChip iso={c.tender.bid_end_at} status={c.tender.status} />
                      </td>
                      <td className="num px-4 py-2.5 text-right">{inrShort(c.tender.tender_value)}</td>
                      <td className="num px-4 py-2.5 text-right">{inrShort(c.our_quote)}</td>
                      <td className="num px-4 py-2.5 text-xs">
                        {p.done}/{p.total}
                      </td>
                      <td className="px-4 py-2.5">{c.owner?.name ?? <span className="text-muted-foreground">—</span>}</td>
                    </tr>
                  );
                })}
            </tbody>
          </table>
        </div>
      )}
      <CardSheet card={open} onClose={() => setOpen(null)} />
    </div>
  );
}

export default function TrackerPage() {
  return (
    <Suspense>
      <TrackerInner />
    </Suspense>
  );
}
