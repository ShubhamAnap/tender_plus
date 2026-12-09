"use client";

import type { Facets } from "@tenderpulse/api-client";
import { useQuery } from "@tanstack/react-query";
import { ChevronDown, Search, X } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { Checkbox, Segmented, Slider, Switch } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { inrShort, istDayKey } from "@/lib/format";
import { type FilterState, useTenderFilters } from "@/lib/tender-filters";
import { cn } from "@/lib/utils";

/** id → name cache so chips can show buyer names. */
export const buyerNames = new Map<string, string>();

function Section({ title, children, defaultOpen = true, count }: { title: string; children: React.ReactNode; defaultOpen?: boolean; count?: number }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <section className="border-b border-border py-3 last:border-0">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        className="flex w-full items-center justify-between rounded text-left text-sm font-semibold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <span>
          {title}
          {!!count && <span className="ml-1.5 rounded bg-primary-soft px-1 text-xs text-primary-text">{count}</span>}
        </span>
        <ChevronDown className={cn("size-4 text-muted-foreground transition-transform", open && "rotate-180")} aria-hidden />
      </button>
      {open && <div className="mt-2.5">{children}</div>}
    </section>
  );
}

function CheckList({
  name,
  buckets,
  selected,
  onChange,
  limit = 6,
}: {
  name: string;
  buckets: { value: string; label: string; count: number }[];
  selected: string[];
  onChange: (v: string[]) => void;
  limit?: number;
}) {
  const [all, setAll] = useState(false);
  // keep selected values visible even when their count is 0 under other filters
  const merged = [...buckets, ...selected.filter((s) => !buckets.some((b) => b.value === s)).map((s) => ({ value: s, label: s, count: 0 }))];
  const shown = all ? merged : merged.slice(0, limit);
  if (!merged.length) return <p className="text-xs text-muted-foreground">No options</p>;
  return (
    <ul className="flex flex-col gap-1.5">
      {shown.map((b) => {
        const id = `${name}-${b.value}`;
        const on = selected.includes(b.value);
        return (
          <li key={b.value} className="flex items-center gap-2">
            <Checkbox id={id} checked={on} onCheckedChange={(c) => onChange(c ? [...selected, b.value] : selected.filter((x) => x !== b.value))} />
            <label htmlFor={id} className="flex-1 cursor-pointer truncate text-sm" title={b.label}>
              {b.label}
            </label>
            <span className="num text-xs text-muted-foreground">{b.count}</span>
          </li>
        );
      })}
      {merged.length > limit && (
        <li>
          <button type="button" className="text-xs font-medium text-primary-text hover:underline" onClick={() => setAll(!all)}>
            {all ? "Show less" : `Show all ${merged.length}`}
          </button>
        </li>
      )}
    </ul>
  );
}

const VALUE_STEPS = [0, 1e5, 5e5, 10e5, 25e5, 50e5, 1e7, 5e7, 10e7, 50e7, Infinity];

function ValueRange({ f, set }: { f: FilterState; set: ReturnType<typeof useTenderFilters>[1] }) {
  const idx = (v: number | null, dflt: number) => (v === null ? dflt : Math.max(0, VALUE_STEPS.findIndex((s) => s >= v)));
  const lo = idx(f.min_value, 0);
  const hi = idx(f.max_value, VALUE_STEPS.length - 1);
  return (
    <div className="flex flex-col gap-3">
      <Slider
        label="Tender value range"
        min={0}
        max={VALUE_STEPS.length - 1}
        step={1}
        value={[lo, hi]}
        onValueChange={([a, b]) =>
          set({ min_value: a === 0 ? null : VALUE_STEPS[a], max_value: b === VALUE_STEPS.length - 1 ? null : VALUE_STEPS[b] })
        }
      />
      <p className="text-xs text-muted-foreground">
        {lo === 0 ? "Any" : inrShort(VALUE_STEPS[lo])} – {hi === VALUE_STEPS.length - 1 ? "Any" : inrShort(VALUE_STEPS[hi])}
      </p>
      <div className="grid grid-cols-2 gap-2">
        <NumberInput label="Min ₹" value={f.min_value} onChange={(v) => set({ min_value: v })} />
        <NumberInput label="Max ₹" value={f.max_value} onChange={(v) => set({ max_value: v })} />
      </div>
    </div>
  );
}

function NumberInput({ label, value, onChange }: { label: string; value: number | null; onChange: (v: number | null) => void }) {
  const [draft, setDraft] = useState<string | null>(null);
  return (
    <div>
      <Label className="text-xs text-muted-foreground">{label}</Label>
      <Input
        inputMode="numeric"
        className="num h-8 text-sm"
        value={draft ?? (value ?? "").toString()}
        onChange={(e) => setDraft(e.target.value.replace(/[^\d.]/g, ""))}
        onBlur={() => {
          if (draft !== null) onChange(draft ? Number(draft) : null);
          setDraft(null);
        }}
        onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
        aria-label={label}
      />
    </div>
  );
}

function BuyerSearch({ selected, onChange }: { selected: string[]; onChange: (v: string[]) => void }) {
  const [q, setQ] = useState("");
  const res = useQuery({
    queryKey: ["buyers", q],
    queryFn: () => api.get<{ id: string; name: string; state: string | null }[]>("/meta/buyers", { q }),
    enabled: q.length >= 2,
  });
  return (
    <div className="flex flex-col gap-2">
      <div className="relative">
        <Search className="pointer-events-none absolute left-2 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" aria-hidden />
        <Input className="h-8 pl-7 text-sm" placeholder="Search buyers…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search buyers" />
      </div>
      {q.length >= 2 && (
        <ul className="max-h-40 overflow-auto rounded-[var(--radius-input)] border border-border" role="listbox" aria-label="Buyer results">
          {res.data?.length === 0 && <li className="px-2 py-1.5 text-xs text-muted-foreground">No buyers found</li>}
          {res.data?.map((b) => (
            <li key={b.id}>
              <button
                type="button"
                className="w-full px-2 py-1.5 text-left text-sm hover:bg-muted"
                onClick={() => {
                  buyerNames.set(b.id, b.name);
                  if (!selected.includes(b.id)) onChange([...selected, b.id]);
                  setQ("");
                }}
              >
                {b.name}
                {b.state && <span className="ml-1 text-xs text-muted-foreground">· {b.state}</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
      {selected.length > 0 && (
        <ul className="flex flex-wrap gap-1">
          {selected.map((id) => (
            <li key={id} className="flex items-center gap-1 rounded-md bg-primary-soft px-1.5 py-0.5 text-xs text-primary-text">
              {buyerNames.get(id) ?? "Buyer"}
              <button type="button" aria-label={`Remove ${buyerNames.get(id) ?? "buyer"}`} onClick={() => onChange(selected.filter((x) => x !== id))}>
                <X className="size-3" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function ChipInput({ values, onChange, placeholder, label }: { values: string[]; onChange: (v: string[]) => void; placeholder: string; label: string }) {
  const [v, setV] = useState("");
  return (
    <div className="flex flex-col gap-1.5">
      <Input
        className="h-8 text-sm"
        placeholder={placeholder}
        aria-label={label}
        value={v}
        onChange={(e) => setV(e.target.value)}
        onKeyDown={(e) => {
          if ((e.key === "Enter" || e.key === ",") && v.trim()) {
            e.preventDefault();
            if (!values.includes(v.trim())) onChange([...values, v.trim()]);
            setV("");
          }
        }}
      />
      {values.length > 0 && (
        <ul className="flex flex-wrap gap-1">
          {values.map((x) => (
            <li key={x} className="flex items-center gap-1 rounded-md bg-danger-soft px-1.5 py-0.5 text-xs text-danger-text">
              −{x}
              <button type="button" aria-label={`Remove ${x}`} onClick={() => onChange(values.filter((y) => y !== x))}>
                <X className="size-3" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Toggle({ id, label, checked, onChange }: { id: string; label: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <div className="flex items-center justify-between gap-2 py-1">
      <label htmlFor={id} className="text-sm">
        {label}
      </label>
      <Switch id={id} checked={checked} onCheckedChange={onChange} />
    </div>
  );
}

function addDays(n: number) {
  return istDayKey(new Date(Date.now() + n * 86_400_000));
}

export function FilterPanel({ facets }: { facets?: Facets }) {
  const [f, set] = useTenderFilters();
  const today = addDays(0);
  const quick = [
    { label: "Today", from: today, to: today },
    { label: "7 days", from: today, to: addDays(7) },
    { label: "30 days", from: today, to: addDays(30) },
  ];
  const gemValue = f.gem === null ? "all" : f.gem ? "gem" : "non";

  return (
    <div className="flex flex-col" aria-label="Filters">
      <Section title="Portal type">
        <Segmented
          label="GeM or non-GeM"
          value={gemValue}
          onChange={(v) => set({ gem: v === "all" ? null : v === "gem" })}
          options={[
            { value: "all", label: "All" },
            { value: "gem", label: "GeM" },
            { value: "non", label: "Non-GeM" },
          ]}
          className="w-full"
        />
      </Section>
      <Section title="Relevance" count={f.relevance_min ? 1 : 0}>
        <Slider label="Minimum relevance" min={0} max={100} step={5} value={[f.relevance_min ?? 0]} onValueChange={([v]) => set({ relevance_min: v ? v : null })} />
        <p className="mt-2 text-xs text-muted-foreground">{f.relevance_min ? `${f.relevance_min} or more` : "Any score"}</p>
      </Section>
      <Section title="Exclude words" defaultOpen={f.exclude.length > 0} count={f.exclude.length}>
        <ChipInput label="Exclude keywords" placeholder="Type a word, press Enter" values={f.exclude} onChange={(v) => set({ exclude: v })} />
      </Section>
      <Section title="Portal" count={f.portal.length}>
        <CheckList name="portal" buckets={facets?.portal ?? []} selected={f.portal} onChange={(v) => set({ portal: v })} />
      </Section>
      <Section title="State" count={f.state.length}>
        <CheckList name="state" buckets={facets?.state ?? []} selected={f.state} onChange={(v) => set({ state: v })} />
      </Section>
      <Section title="Buyer" defaultOpen={f.buyer.length > 0} count={f.buyer.length}>
        <BuyerSearch selected={f.buyer} onChange={(v) => set({ buyer: v })} />
      </Section>
      <Section title="Category" count={f.category.length}>
        <CheckList name="category" buckets={facets?.category ?? []} selected={f.category} onChange={(v) => set({ category: v })} />
      </Section>
      <Section title="Tender type" count={f.tender_type.length}>
        <CheckList name="tender_type" buckets={facets?.tender_type ?? []} selected={f.tender_type} onChange={(v) => set({ tender_type: v })} />
      </Section>
      <Section title="Value" count={f.min_value !== null || f.max_value !== null ? 1 : 0}>
        <ValueRange f={f} set={set} />
      </Section>
      <Section title="EMD & exemptions" count={[f.max_emd, f.msme_exempt, f.startup_exempt, f.surety_bond].filter((x) => x !== null).length}>
        <NumberInput label="Max EMD ₹" value={f.max_emd} onChange={(v) => set({ max_emd: v })} />
        <div className="mt-2">
          <Toggle id="msme" label="MSME exempt from EMD" checked={!!f.msme_exempt} onChange={(v) => set({ msme_exempt: v || null })} />
          <Toggle id="startup" label="Startup exempt" checked={!!f.startup_exempt} onChange={(v) => set({ startup_exempt: v || null })} />
          <Toggle id="surety" label="Surety bond accepted" checked={!!f.surety_bond} onChange={(v) => set({ surety_bond: v || null })} />
        </div>
      </Section>
      <Section title="Deadline" count={f.deadline_from || f.deadline_to ? 1 : 0}>
        <div className="flex flex-wrap gap-1.5">
          {quick.map((qk) => {
            const on = f.deadline_from === qk.from && f.deadline_to === qk.to;
            return (
              <Button
                key={qk.label}
                size="sm"
                variant={on ? "primary" : "secondary"}
                aria-pressed={on}
                onClick={() => set(on ? { deadline_from: null, deadline_to: null } : { deadline_from: qk.from, deadline_to: qk.to })}
              >
                {qk.label}
              </Button>
            );
          })}
        </div>
        <div className="mt-2 grid grid-cols-2 gap-2">
          <Input type="date" className="h-8 text-xs" aria-label="Deadline from" value={f.deadline_from ?? ""} onChange={(e) => set({ deadline_from: e.target.value || null })} />
          <Input type="date" className="h-8 text-xs" aria-label="Deadline to" value={f.deadline_to ?? ""} onChange={(e) => set({ deadline_to: e.target.value || null })} />
        </div>
      </Section>
      <Section title="Published" defaultOpen={!!(f.published_from || f.published_to)} count={f.published_from || f.published_to ? 1 : 0}>
        <div className="grid grid-cols-2 gap-2">
          <Input type="date" className="h-8 text-xs" aria-label="Published from" value={f.published_from ?? ""} onChange={(e) => set({ published_from: e.target.value || null })} />
          <Input type="date" className="h-8 text-xs" aria-label="Published to" value={f.published_to ?? ""} onChange={(e) => set({ published_to: e.target.value || null })} />
        </div>
      </Section>
      <Section title="Status" count={f.status.length}>
        <CheckList name="status" buckets={facets?.status ?? []} selected={f.status} onChange={(v) => set({ status: v })} />
      </Section>
      <Section title="More" count={[f.tracked, f.has_corrigendum, f.has_results].filter(Boolean).length}>
        <Toggle id="tracked" label="Tracked only" checked={!!f.tracked} onChange={(v) => set({ tracked: v || null })} />
        <Toggle id="corr" label="Has corrigendum" checked={!!f.has_corrigendum} onChange={(v) => set({ has_corrigendum: v || null })} />
        <Toggle id="res" label="Has results" checked={!!f.has_results} onChange={(v) => set({ has_results: v || null })} />
      </Section>
    </div>
  );
}
