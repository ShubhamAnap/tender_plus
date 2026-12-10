"use client";

import type { Facets, TenderListItem } from "@tenderpulse/api-client";
import { useQuery } from "@tanstack/react-query";
import { useVirtualizer } from "@tanstack/react-virtual";
import { ChevronLeft, ChevronRight, FileText, GitCompareArrows, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Badge, Card, Tooltip } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { dateOnly, inrShort, istDayKey, TENDER_TYPE_LABELS } from "@/lib/format";
import { type FilterState, toApiQuery, useTenderFilters } from "@/lib/tender-filters";
import { cn } from "@/lib/utils";
import { QuickActions, TrackButton } from "./actions";
import { DeadlineChip, DemoBadge, PortalChip, RelevanceBadge, StatusBadge } from "./chips";
import { buyerNames } from "./filter-panel";

/* ---------- column chooser ---------- */

export const OPTIONAL_COLUMNS = [
  { key: "portal", label: "Portal" },
  { key: "state", label: "State" },
  { key: "type", label: "Tender type" },
  { key: "value", label: "Value" },
  { key: "emd", label: "EMD" },
  { key: "deadline", label: "Deadline" },
  { key: "status", label: "Status" },
  { key: "corrigendum", label: "Corrigendum" },
  { key: "docs", label: "Docs" },
] as const;
export type OptionalColumn = (typeof OPTIONAL_COLUMNS)[number]["key"];
const DEFAULT_COLUMNS: OptionalColumn[] = ["portal", "value", "emd", "deadline", "corrigendum"];

export function useColumns() {
  const [cols, setCols] = useState<OptionalColumn[]>(DEFAULT_COLUMNS);
  useEffect(() => {
    try {
      const s = localStorage.getItem("tp.columns.v2");
      if (s) setCols(JSON.parse(s));
    } catch {}
  }, []);
  const update = (c: OptionalColumn[]) => {
    setCols(c);
    localStorage.setItem("tp.columns.v2", JSON.stringify(c));
  };
  return [cols, update] as const;
}

/* ---------- active filter chips ---------- */

export function ActiveChips({ facets }: { facets?: Facets }) {
  const [f, set] = useTenderFilters();
  const label = (dim: keyof Facets, v: string) => facets?.[dim]?.find((b) => b.value === v)?.label ?? v;
  const chips: { key: string; text: string; clear: () => void }[] = [];
  const arr = (k: "state" | "portal" | "category" | "status" | "tender_type", name: string) =>
    f[k].forEach((v) => chips.push({ key: `${k}:${v}`, text: `${name}: ${label(k, v)}`, clear: () => set({ [k]: f[k].filter((x) => x !== v) }) }));
  if (f.q) chips.push({ key: "q", text: `“${f.q}”`, clear: () => set({ q: "" }) });
  f.exclude.forEach((v) => chips.push({ key: `ex:${v}`, text: `Not: ${v}`, clear: () => set({ exclude: f.exclude.filter((x) => x !== v) }) }));
  if (f.gem !== null) chips.push({ key: "gem", text: f.gem ? "GeM only" : "Non-GeM", clear: () => set({ gem: null }) });
  arr("portal", "Portal");
  arr("state", "State");
  f.buyer.forEach((v) => chips.push({ key: `b:${v}`, text: `Buyer: ${buyerNames.get(v) ?? "…"}`, clear: () => set({ buyer: f.buyer.filter((x) => x !== v) }) }));
  arr("category", "Category");
  arr("tender_type", "Type");
  arr("status", "Status");
  if (f.relevance_min) chips.push({ key: "rel", text: `Relevance ≥ ${f.relevance_min}`, clear: () => set({ relevance_min: null }) });
  if (f.min_value !== null || f.max_value !== null)
    chips.push({ key: "val", text: `Value ${f.min_value !== null ? inrShort(f.min_value) : "any"} – ${f.max_value !== null ? inrShort(f.max_value) : "any"}`, clear: () => set({ min_value: null, max_value: null }) });
  if (f.max_emd !== null) chips.push({ key: "emd", text: `EMD ≤ ${inrShort(f.max_emd)}`, clear: () => set({ max_emd: null }) });
  if (f.deadline_from || f.deadline_to)
    chips.push({ key: "dl", text: `Deadline ${f.deadline_from ? dateOnly(f.deadline_from) : "…"} – ${f.deadline_to ? dateOnly(f.deadline_to) : "…"}`, clear: () => set({ deadline_from: null, deadline_to: null }) });
  if (f.published_from || f.published_to)
    chips.push({ key: "pub", text: `Published ${f.published_from ? dateOnly(f.published_from) : "…"} – ${f.published_to ? dateOnly(f.published_to) : "…"}`, clear: () => set({ published_from: null, published_to: null }) });
  const flags: [keyof FilterState, string][] = [
    ["msme_exempt", "MSME exempt"],
    ["startup_exempt", "Startup exempt"],
    ["surety_bond", "Surety bond"],
    ["tracked", "Tracked"],
    ["has_corrigendum", "Has corrigendum"],
    ["has_results", "Has results"],
  ];
  flags.forEach(([k, t]) => f[k] && chips.push({ key: k, text: t, clear: () => set({ [k]: null }) }));

  if (!chips.length) return null;
  return (
    <ul className="flex flex-wrap items-center gap-1.5" aria-label="Active filters">
      {chips.map((c) => (
        <li key={c.key}>
          <button
            type="button"
            onClick={c.clear}
            className="flex items-center gap-1 rounded-full border border-border bg-card px-2.5 py-0.5 text-xs hover:border-danger/50 hover:text-danger-text"
            aria-label={`Remove filter ${c.text}`}
          >
            {c.text}
            <X className="size-3" aria-hidden />
          </button>
        </li>
      ))}
      <li>
        <Button
          variant="link"
          size="sm"
          onClick={() =>
            set({
              q: "", exclude: [], state: [], portal: [], buyer: [], category: [], status: [], tender_type: [],
              min_value: null, max_value: null, min_emd: null, max_emd: null, relevance_min: null,
              deadline_from: null, deadline_to: null, published_from: null, published_to: null,
              gem: null, msme_exempt: null, startup_exempt: null, surety_bond: null, tracked: null, has_corrigendum: null, has_results: null,
            })
          }
        >
          Clear all
        </Button>
      </li>
    </ul>
  );
}

/* ---------- table (virtualised) ---------- */

export function TenderTable({
  rows,
  columns,
  selected,
  onSelect,
  onOpen,
  onEndReached,
  loadingMore,
}: {
  rows: TenderListItem[];
  columns: OptionalColumn[];
  selected: number;
  onSelect: (i: number) => void;
  onOpen: (t: TenderListItem) => void;
  onEndReached: () => void;
  loadingMore: boolean;
}) {
  const parent = useRef<HTMLDivElement>(null);
  const v = useVirtualizer({ count: rows.length, getScrollElement: () => parent.current, estimateSize: () => 60, overscan: 12 });
  const items = v.getVirtualItems();
  const last = items[items.length - 1];
  useEffect(() => {
    if (last && last.index >= rows.length - 10) onEndReached();
  }, [last, rows.length, onEndReached]);
  useEffect(() => {
    if (selected >= 0) v.scrollToIndex(selected, { align: "auto" });
  }, [selected, v]);

  const has = (c: OptionalColumn) => columns.includes(c);
  const padTop = items[0]?.start ?? 0;
  const padBottom = v.getTotalSize() - (last?.end ?? 0);

  return (
    <div ref={parent} className="h-[calc(100dvh-15rem)] min-h-96 overflow-auto rounded-[var(--radius-card)] border border-border bg-card" data-testid="tender-table">
      <table className="w-full min-w-[820px] table-fixed text-sm">
        <caption className="sr-only">Tenders. Use j and k to move, Enter to open.</caption>
        <thead className="sticky top-0 z-10 bg-muted/95 text-xs text-muted-foreground backdrop-blur">
          <tr>
            <th scope="col" className="w-11 px-2 py-2">
              <span className="sr-only">Track</span>
            </th>
            <th scope="col" className="w-14 px-1 py-2 text-left font-medium">Score</th>
            <th scope="col" className="px-2 py-2 text-left font-medium">Tender</th>
            {has("portal") && <th scope="col" className="w-40 px-2 py-2 text-left font-medium">Portal</th>}
            {has("state") && <th scope="col" className="w-28 px-2 py-2 text-left font-medium">State</th>}
            {has("type") && <th scope="col" className="w-20 px-2 py-2 text-left font-medium">Type</th>}
            {has("value") && <th scope="col" className="w-24 px-2 py-2 text-right font-medium">Value</th>}
            {has("emd") && <th scope="col" className="w-32 px-2 py-2 text-right font-medium">EMD</th>}
            {has("deadline") && <th scope="col" className="w-28 px-2 py-2 text-left font-medium">Deadline</th>}
            {has("status") && <th scope="col" className="w-28 px-2 py-2 text-left font-medium">Status</th>}
            {has("corrigendum") && (
              <th scope="col" className="w-10 px-1 py-2">
                <GitCompareArrows className="mx-auto size-3.5" aria-label="Corrigenda" />
              </th>
            )}
            {has("docs") && (
              <th scope="col" className="w-10 px-1 py-2">
                <FileText className="mx-auto size-3.5" aria-label="Documents" />
              </th>
            )}
          </tr>
        </thead>
        <tbody>
          {padTop > 0 && (
            <tr aria-hidden>
              <td style={{ height: padTop }} />
            </tr>
          )}
          {items.map((it) => {
            const t = rows[it.index];
            const sel = it.index === selected;
            return (
              <tr
                key={t.id}
                data-index={it.index}
                ref={v.measureElement}
                aria-selected={sel}
                onClick={() => {
                  onSelect(it.index);
                  onOpen(t);
                }}
                className={cn("group cursor-pointer border-t border-border hover:bg-muted/60", sel && "bg-primary-soft/60 hover:bg-primary-soft/60")}
              >
                <td className="px-2 py-2 align-top" onClick={(e) => e.stopPropagation()}>
                  <TrackButton t={t} />
                </td>
                <td className="px-1 py-2.5 align-top">
                  <RelevanceBadge score={t.relevance_score} aiRelevant={t.ai_relevant} aiReason={t.ai_reason} />
                </td>
                <td className="relative px-2 py-2 align-top">
                  <a
                    href={`/tenders/${t.id}`}
                    className="line-clamp-2 font-semibold hover:text-primary-text hover:underline"
                    onClick={(e) => {
                      if (e.metaKey || e.ctrlKey) return;
                      e.preventDefault();
                    }}
                  >
                    {t.title}
                  </a>
                  <div className="mt-0.5 flex items-center gap-1.5 text-xs text-muted-foreground">
                    <span className="truncate">
                      {t.buyer?.name ?? "—"}
                      {t.state && !has("state") ? ` · ${t.state}` : ""}
                    </span>
                    <DemoBadge show={t.is_demo} />
                    <div
                      className={cn(
                        "absolute right-1 bottom-1 rounded-md border border-border bg-card opacity-0 shadow-sm transition-opacity group-focus-within:opacity-100 group-hover:opacity-100",
                        sel && "opacity-100",
                      )}
                      onClick={(e) => e.stopPropagation()}
                    >
                      <QuickActions t={t} />
                    </div>
                  </div>
                </td>
                {has("portal") && (
                  <td className="px-2 py-2.5 align-top">
                    <PortalChip name={t.portal.name} family={t.portal.family} />
                  </td>
                )}
                {has("state") && <td className="truncate px-2 py-2.5 align-top text-sm">{t.state ?? "—"}</td>}
                {has("type") && <td className="px-2 py-2.5 align-top text-sm">{TENDER_TYPE_LABELS[t.tender_type] ?? t.tender_type}</td>}
                {has("value") && <td className="num px-2 py-2.5 text-right align-top whitespace-nowrap">{inrShort(t.tender_value)}</td>}
                {has("emd") && (
                  <td className="num px-2 py-2.5 text-right align-top whitespace-nowrap">
                    {inrShort(t.emd_amount)}
                    {t.emd_exempt_msme && (
                      <Tooltip content="MSME exempt from EMD">
                        <span tabIndex={0} className="ml-1 rounded bg-success-soft px-1 font-sans text-[10px] font-semibold text-success-text">
                          MSME
                        </span>
                      </Tooltip>
                    )}
                  </td>
                )}
                {has("deadline") && (
                  <td className="px-2 py-2.5 align-top">
                    <DeadlineChip iso={t.bid_end_at} status={t.status} />
                  </td>
                )}
                {has("status") && (
                  <td className="px-2 py-2.5 align-top">
                    <StatusBadge status={t.status} />
                  </td>
                )}
                {has("corrigendum") && (
                  <td className="px-1 py-2.5 text-center align-top">
                    {t.corrigenda_count > 0 ? (
                      <Tooltip content={`${t.corrigenda_count} corrigend${t.corrigenda_count === 1 ? "um" : "a"}`}>
                        <span tabIndex={0} className="inline-flex items-center gap-0.5 text-xs font-medium text-warning-text">
                          <GitCompareArrows className="size-3.5" aria-hidden />
                          {t.corrigenda_count}
                        </span>
                      </Tooltip>
                    ) : null}
                  </td>
                )}
                {has("docs") && <td className="num px-1 py-2.5 text-center align-top text-xs text-muted-foreground">{t.docs_count || ""}</td>}
              </tr>
            );
          })}
          {padBottom > 0 && (
            <tr aria-hidden>
              <td style={{ height: padBottom }} />
            </tr>
          )}
        </tbody>
      </table>
      {loadingMore && <p className="py-3 text-center text-xs text-muted-foreground">Loading more…</p>}
    </div>
  );
}

/* ---------- cards ---------- */

export function TenderCards({ rows, onOpen, selected }: { rows: TenderListItem[]; onOpen: (t: TenderListItem) => void; selected: number }) {
  return (
    <ul className="grid grid-cols-1 gap-3 md:grid-cols-2 md:gap-4 2xl:grid-cols-3">
      {rows.map((t, i) => (
        <li key={t.id} className="min-w-0">
          <Card
            className={cn("group flex h-full cursor-pointer flex-col gap-3 p-4 transition-colors hover:border-primary/40", i === selected && "border-primary ring-1 ring-primary")}
            onClick={() => onOpen(t)}
          >
            <div className="flex items-start gap-3">
              <RelevanceBadge score={t.relevance_score} aiRelevant={t.ai_relevant} aiReason={t.ai_reason} />
              <div className="min-w-0 flex-1">
                <p className="line-clamp-2 font-semibold">{t.title}</p>
                <p className="mt-0.5 truncate text-xs text-muted-foreground">{t.buyer?.name ?? "—"}</p>
              </div>
              <DeadlineChip iso={t.bid_end_at} status={t.status} />
            </div>
            <dl className="grid grid-cols-3 gap-2 text-xs">
              <div>
                <dt className="text-muted-foreground">Value</dt>
                <dd className="num font-medium">{inrShort(t.tender_value)}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">EMD</dt>
                <dd className="num font-medium">{inrShort(t.emd_amount)}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">State</dt>
                <dd className="truncate font-medium">{t.state ?? "—"}</dd>
              </div>
            </dl>
            <div className="mt-auto flex items-center justify-between gap-2" onClick={(e) => e.stopPropagation()}>
              <div className="flex min-w-0 items-center gap-1.5">
                <PortalChip name={t.portal.name} family={t.portal.family} />
                {t.tender_type !== "open" && <Badge tone="info">{TENDER_TYPE_LABELS[t.tender_type]}</Badge>}
                <DemoBadge show={t.is_demo} />
              </div>
              <QuickActions t={t} />
            </div>
          </Card>
        </li>
      ))}
    </ul>
  );
}

/* ---------- calendar (deadlines by day) ---------- */

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export function TenderCalendar({ onOpen }: { onOpen: (t: TenderListItem) => void }) {
  const [f, set] = useTenderFilters();
  const [month, setMonth] = useState(() => istDayKey(new Date()).slice(0, 7));
  const [y, m] = month.split("-").map(Number);
  const first = new Date(Date.UTC(y, m - 1, 1));
  const daysIn = new Date(Date.UTC(y, m, 0)).getUTCDate();
  const offset = (first.getUTCDay() + 6) % 7;
  const from = `${month}-01`;
  const to = `${month}-${String(daysIn).padStart(2, "0")}`;
  const q = useQuery({
    queryKey: ["tenders", "calendar", toApiQuery(f), month],
    queryFn: () => api.get<{ items: TenderListItem[]; total: number }>("/tenders", { ...toApiQuery(f), deadline_from: from, deadline_to: to, page_size: 500, sort: "deadline" }),
  });
  const byDay = useMemo(() => {
    const map = new Map<string, TenderListItem[]>();
    q.data?.items.forEach((t) => {
      if (!t.bid_end_at) return;
      const k = istDayKey(t.bid_end_at);
      map.set(k, [...(map.get(k) ?? []), t]);
    });
    return map;
  }, [q.data]);
  const today = istDayKey(new Date());
  const shift = (n: number) => {
    const d = new Date(Date.UTC(y, m - 1 + n, 1));
    setMonth(`${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}`);
  };
  const title = first.toLocaleString("en-IN", { month: "long", year: "numeric", timeZone: "UTC" });

  return (
    <Card className="p-4">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-base font-semibold">
          Deadlines in {title} <span className="text-sm font-normal text-muted-foreground">· {q.data?.total ?? "…"} tenders</span>
        </h2>
        <div className="flex items-center gap-1">
          <Button variant="ghost" size="icon-sm" aria-label="Previous month" onClick={() => shift(-1)}>
            <ChevronLeft />
          </Button>
          <Button variant="secondary" size="sm" onClick={() => setMonth(today.slice(0, 7))}>
            Today
          </Button>
          <Button variant="ghost" size="icon-sm" aria-label="Next month" onClick={() => shift(1)}>
            <ChevronRight />
          </Button>
        </div>
      </div>
      <div className="grid grid-cols-7 gap-px overflow-hidden rounded-[var(--radius-input)] border border-border bg-border text-xs" role="grid" aria-label={`Deadlines calendar ${title}`}>
        {WEEKDAYS.map((d) => (
          <div key={d} role="columnheader" className="bg-muted px-2 py-1.5 font-medium text-muted-foreground">
            {d}
          </div>
        ))}
        {Array.from({ length: offset }).map((_, i) => (
          <div key={`e${i}`} className="min-h-28 bg-card/50" />
        ))}
        {Array.from({ length: daysIn }).map((_, i) => {
          const day = `${month}-${String(i + 1).padStart(2, "0")}`;
          const list = byDay.get(day) ?? [];
          return (
            <div key={day} role="gridcell" className={cn("flex min-h-28 flex-col gap-1 bg-card p-1.5", day === today && "ring-2 ring-inset ring-primary")}>
              <span className={cn("num text-xs", day === today ? "font-bold text-primary-text" : "text-muted-foreground")}>{i + 1}</span>
              {list.slice(0, 3).map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => onOpen(t)}
                  title={t.title}
                  className={cn(
                    "truncate rounded px-1 py-0.5 text-left text-[11px] font-medium",
                    t.relevance_score >= 70 ? "bg-primary text-primary-foreground" : t.relevance_score >= 40 ? "bg-primary-soft text-primary-text" : "bg-muted",
                  )}
                >
                  {t.title}
                </button>
              ))}
              {list.length > 3 && (
                <button
                  type="button"
                  className="text-left text-[11px] font-medium text-primary-text hover:underline"
                  onClick={() => set({ deadline_from: day, deadline_to: day, view: "table" })}
                >
                  +{list.length - 3} more
                </button>
              )}
            </div>
          );
        })}
      </div>
      <p className="mt-2 text-xs text-muted-foreground">Darker = higher relevance. Click a tender to preview it.</p>
    </Card>
  );
}
