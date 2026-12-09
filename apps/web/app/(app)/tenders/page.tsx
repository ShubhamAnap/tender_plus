"use client";

import type { Facets, Page, SavedViewOut, TenderListItem } from "@tenderpulse/api-client";
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BellPlus, Bookmark, CalendarDays, Columns3, Download, LayoutGrid, Search, SlidersHorizontal, Table2, Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { FilterPanel } from "@/components/tenders/filter-panel";
import { PreviewDrawer } from "@/components/tenders/preview-drawer";
import { ActiveChips, OPTIONAL_COLUMNS, TenderCalendar, TenderCards, TenderTable, useColumns } from "@/components/tenders/views";
import { Button } from "@/components/ui/button";
import { Input, NativeSelect } from "@/components/ui/input";
import { Dialog, DialogContent, DialogFooter, Menu, MenuCheckboxItem, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger, Sheet } from "@/components/ui/overlays";
import { Checkbox, Kbd, Segmented, Tabs, TabsList, TabsTrigger } from "@/components/ui/primitives";
import { CardsSkeleton, EmptyState, ErrorState, PageHeader, TableSkeleton } from "@/components/ui/states";
import { api, download } from "@/lib/api";
import { num } from "@/lib/format";
import { errMsg, useHotkeys, useIsMobile, useTrack } from "@/lib/hooks";
import { activeFilterCount, FILTER_KEYS, SORTS, TABS, toApiQuery, useTenderFilters } from "@/lib/tender-filters";

const TAB_LABELS: Record<(typeof TABS)[number], string> = { all: "All", fresh: "Fresh", live: "Live", archive: "Archive", favourite: "Favourite" };
const TAB_HINTS: Record<(typeof TABS)[number], string> = {
  all: "Every tender",
  fresh: "Published in the last 24 hours",
  live: "Open for bidding",
  archive: "Closed, awarded or cancelled",
  favourite: "Starred by you",
};
const PAGE_SIZE = 100;

function SearchBox() {
  const [f, set] = useTenderFilters();
  const [v, setV] = useState(f.q);
  useEffect(() => setV(f.q), [f.q]);
  useEffect(() => {
    const id = setTimeout(() => v !== f.q && set({ q: v }), 350);
    return () => clearTimeout(id);
  }, [v, f.q, set]);
  return (
    <div className="relative min-w-56 flex-1">
      <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
      <Input
        data-page-search
        type="search"
        className="pl-8 pr-10"
        placeholder='Search title, buyer, ref no — try "lithium battery" -inverter'
        value={v}
        onChange={(e) => setV(e.target.value)}
        aria-label="Search tenders"
      />
      <Kbd className="absolute right-2 top-1/2 hidden -translate-y-1/2 sm:inline-flex">/</Kbd>
    </div>
  );
}

function SaveViewDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const [f] = useTenderFilters();
  const [columns] = useColumns();
  const [name, setName] = useState("");
  const [isDefault, setDefault] = useState(false);
  const qc = useQueryClient();
  const m = useMutation({
    mutationFn: () =>
      api.post("/saved-views", {
        name,
        page: "tenders",
        filters: { ...toApiQuery(f), view: f.view },
        columns,
        is_default: isDefault,
      }),
    onSuccess: () => {
      toast.success(`View “${name}” saved`);
      qc.invalidateQueries({ queryKey: ["saved-views"] });
      onOpenChange(false);
      setName("");
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="Save view" description="Saves the current tab, filters, sort, view and columns.">
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (name.trim()) m.mutate();
          }}
        >
          <Input autoFocus placeholder="e.g. UP solar > ₹50 L" value={name} onChange={(e) => setName(e.target.value)} aria-label="View name" required />
          <label className="flex items-center gap-2 text-sm">
            <Checkbox checked={isDefault} onCheckedChange={(c) => setDefault(c === true)} /> Open this view by default
          </label>
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={m.isPending}>
              Save view
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function Explorer() {
  const router = useRouter();
  const qc = useQueryClient();
  const [f, set] = useTenderFilters();
  const [columns, setColumns] = useColumns();
  const [preview, setPreview] = useState<string | null>(null);
  const [selected, setSelected] = useState(-1);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [saveOpen, setSaveOpen] = useState(false);
  const [exporting, setExporting] = useState(false);
  const track = useTrack();
  const query = useMemo(() => toApiQuery(f), [f]);

  const facets = useQuery({ queryKey: ["tenders", "facets", query], queryFn: () => api.get<Facets>("/tenders/facets", query), placeholderData: (p) => p });
  const list = useInfiniteQuery({
    queryKey: ["tenders", "list", query],
    queryFn: ({ pageParam }) => api.get<Page<TenderListItem>>("/tenders", { ...query, page: pageParam, page_size: PAGE_SIZE }),
    initialPageParam: 1,
    getNextPageParam: (last) => (last.page * last.page_size < last.total ? last.page + 1 : undefined),
    placeholderData: (p) => p,
  });
  const views = useQuery({ queryKey: ["saved-views"], queryFn: () => api.get<SavedViewOut[]>("/saved-views") });
  const tenderViews = views.data?.filter((v) => v.page === "tenders") ?? [];

  // Apply the default saved view once, when the URL has no filters.
  const [appliedDefault, setAppliedDefault] = useState(false);
  useEffect(() => {
    if (appliedDefault || !views.data) return;
    setAppliedDefault(true);
    const def = tenderViews.find((v) => v.is_default);
    if (def && activeFilterCount(f) === 0 && f.tab === "live") applyView(def);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [views.data]);

  const rows = useMemo(() => list.data?.pages.flatMap((p) => p.items) ?? [], [list.data]);
  // Phones get cards instead of the wide table.
  const isMobile = useIsMobile();
  const view = isMobile && f.view === "table" ? "cards" : f.view;
  const total = list.data?.pages[0]?.total;
  useEffect(() => setSelected(-1), [query]);

  const onEndReached = useCallback(() => {
    if (list.hasNextPage && !list.isFetchingNextPage) list.fetchNextPage();
  }, [list]);

  function applyView(v: SavedViewOut) {
    const fl = v.filters as Record<string, unknown>;
    const next: Record<string, unknown> = Object.fromEntries(FILTER_KEYS.map((k) => [k, null]));
    for (const [k, val] of Object.entries(fl)) next[k] = Array.isArray(val) ? val.map(String) : val;
    set(next as Parameters<typeof set>[0]);
    if (v.columns?.length) setColumns(v.columns as typeof columns);
    toast.success(`View “${v.name}” applied`);
  }

  const deleteView = useMutation({
    mutationFn: (id: string) => api.del(`/saved-views/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["saved-views"] }),
  });

  async function exportExcel() {
    setExporting(true);
    try {
      const name = await download("/tenders/export.xlsx", query);
      toast.success(`Exported ${num(total ?? 0)} tenders`, { description: name });
    } catch (e) {
      toast.error(errMsg(e));
    } finally {
      setExporting(false);
    }
  }

  function createAlert() {
    const params = new URLSearchParams();
    params.set("from", JSON.stringify(query));
    router.push(`/alerts/new?${params}`);
  }

  useHotkeys({
    j: () => setSelected((s) => Math.min(rows.length - 1, s + 1)),
    k: () => setSelected((s) => Math.max(0, s - 1)),
    Enter: () => selected >= 0 && rows[selected] && router.push(`/tenders/${rows[selected].id}`),
    " ": () => selected >= 0 && rows[selected] && setPreview(rows[selected].id),
    t: () => selected >= 0 && rows[selected] && track.mutate(rows[selected]),
    e: () => void exportExcel(),
    f: () => setFiltersOpen(true),
  });

  const nActive = activeFilterCount(f);

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="Tenders"
        description={
          <span aria-live="polite">
            {total === undefined ? "Loading…" : `${num(total)} tender${total === 1 ? "" : "s"}`} · {TAB_HINTS[f.tab]}
          </span>
        }
        actions={
          <>
            <Menu>
              <MenuTrigger asChild>
                <Button variant="secondary" aria-label="Saved views">
                  <Bookmark /> <span className="max-sm:hidden">Views</span>
                </Button>
              </MenuTrigger>
              <MenuContent className="w-64">
                <MenuLabel>Saved views</MenuLabel>
                {tenderViews.length === 0 && <p className="px-2 py-1.5 text-xs text-muted-foreground">No saved views yet</p>}
                {tenderViews.map((v) => (
                  <MenuItem key={v.id} onSelect={() => applyView(v)} className="justify-between">
                    <span className="truncate">
                      {v.name}
                      {v.is_default && <span className="ml-1 text-xs text-muted-foreground">(default)</span>}
                    </span>
                    <button
                      type="button"
                      aria-label={`Delete view ${v.name}`}
                      className="rounded p-0.5 text-muted-foreground hover:text-danger-text"
                      onClick={(e) => {
                        e.stopPropagation();
                        e.preventDefault();
                        deleteView.mutate(v.id);
                      }}
                    >
                      <Trash2 className="size-3.5" />
                    </button>
                  </MenuItem>
                ))}
                <MenuSeparator />
                <MenuItem onSelect={() => setSaveOpen(true)}>Save current view…</MenuItem>
              </MenuContent>
            </Menu>
            <Button variant="secondary" onClick={createAlert}>
              <BellPlus /> Create alert
            </Button>
            <Button variant="primary" onClick={exportExcel} loading={exporting} data-testid="export-excel">
              <Download /> Export<span className="max-sm:hidden"> Excel</span>
            </Button>
          </>
        }
      />

      <Tabs value={f.tab} onValueChange={(v) => set({ tab: v as (typeof TABS)[number] })}>
        <TabsList aria-label="Tender lists">
          {TABS.map((t) => (
            <TabsTrigger key={t} value={t} aria-controls="tender-results">
              {TAB_LABELS[t]}
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>

      <div className="flex gap-6" id="tender-results">
        <aside className="hidden w-60 shrink-0 lg:block" aria-label="Filter panel">
          <div className="sticky top-20 max-h-[calc(100dvh-6rem)] overflow-y-auto pr-1">
            <FilterPanel facets={facets.data} />
          </div>
        </aside>

        <div className="flex min-w-0 flex-1 flex-col gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <SearchBox />
            <Button variant="secondary" className="lg:hidden" onClick={() => setFiltersOpen(true)}>
              <SlidersHorizontal /> Filters{nActive ? ` (${nActive})` : ""}
            </Button>
            <NativeSelect aria-label="Sort by" value={f.sort} onChange={(e) => set({ sort: e.target.value })} className="w-auto">
              {SORTS.map((s) => (
                <option key={s.value} value={s.value}>
                  {s.label}
                </option>
              ))}
            </NativeSelect>
            <Segmented
              label="View"
              value={view}
              onChange={(v) => set({ view: v })}
              options={[
                ...(isMobile ? [] : [{ value: "table" as const, label: "Table", icon: <Table2 className="size-3.5" /> }]),
                { value: "cards", label: "Cards", icon: <LayoutGrid className="size-3.5" /> },
                { value: "calendar", label: "Calendar", icon: <CalendarDays className="size-3.5" /> },
              ]}
            />
            {view === "table" && (
              <Menu>
                <MenuTrigger asChild>
                  <Button variant="ghost" size="icon" aria-label="Choose columns">
                    <Columns3 />
                  </Button>
                </MenuTrigger>
                <MenuContent>
                  <MenuLabel>Columns</MenuLabel>
                  {OPTIONAL_COLUMNS.map((c) => (
                    <MenuCheckboxItem
                      key={c.key}
                      checked={columns.includes(c.key)}
                      onSelect={(e) => e.preventDefault()}
                      onCheckedChange={(on) => setColumns(on ? [...columns, c.key] : columns.filter((x) => x !== c.key))}
                    >
                      {c.label}
                    </MenuCheckboxItem>
                  ))}
                </MenuContent>
              </Menu>
            )}
          </div>
          <ActiveChips facets={facets.data} />

          {list.isError ? (
            <ErrorState error={list.error} onRetry={() => list.refetch()} />
          ) : view === "calendar" ? (
            <TenderCalendar onOpen={(t) => setPreview(t.id)} />
          ) : !list.data ? (
            view === "cards" ? <CardsSkeleton count={6} /> : <TableSkeleton rows={10} cols={7} />
          ) : rows.length === 0 ? (
            <EmptyState
              title="No tenders match these filters"
              description={f.tab === "favourite" ? "Star tenders with the heart icon to collect them here." : "Try removing a filter or widening the date range."}
              action={
                nActive > 0 ? (
                  <Button variant="secondary" onClick={() => set(Object.fromEntries(FILTER_KEYS.map((k) => [k, null])) as Parameters<typeof set>[0])}>
                    Clear filters
                  </Button>
                ) : undefined
              }
            />
          ) : view === "cards" ? (
            <>
              <TenderCards rows={rows} selected={selected} onOpen={(t) => setPreview(t.id)} />
              {list.hasNextPage && (
                <Button variant="secondary" className="self-center" loading={list.isFetchingNextPage} onClick={() => list.fetchNextPage()}>
                  Load more
                </Button>
              )}
            </>
          ) : (
            <TenderTable
              rows={rows}
              columns={columns}
              selected={selected}
              onSelect={setSelected}
              onOpen={(t) => setPreview(t.id)}
              onEndReached={onEndReached}
              loadingMore={list.isFetchingNextPage}
            />
          )}
          <p className="text-xs text-muted-foreground">
            <Kbd>j</Kbd>/<Kbd>k</Kbd> move · <Kbd>Space</Kbd> preview · <Kbd>Enter</Kbd> open · <Kbd>t</Kbd> track · <Kbd>e</Kbd> export · <Kbd>f</Kbd> filters
          </p>
        </div>
      </div>

      <Sheet open={filtersOpen} onOpenChange={setFiltersOpen} title="Filters" side="left" className="sm:max-w-sm">
        <FilterPanel facets={facets.data} />
      </Sheet>
      <PreviewDrawer id={preview} onOpenChange={(o) => !o && setPreview(null)} />
      <SaveViewDialog open={saveOpen} onOpenChange={setSaveOpen} />
    </div>
  );
}

export default function TendersPage() {
  return (
    <Suspense>
      <Explorer />
    </Suspense>
  );
}
