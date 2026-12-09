"use client";

import type { Query } from "@tenderpulse/api-client";
import {
  parseAsArrayOf,
  parseAsBoolean,
  parseAsFloat,
  parseAsInteger,
  parseAsString,
  parseAsStringLiteral,
  useQueryStates,
} from "nuqs";

export const TABS = ["live", "fresh", "archive", "favourite", "all"] as const;
export const VIEWS = ["table", "cards", "calendar"] as const;
export const SORTS = [
  { value: "deadline", label: "Deadline (soonest)" },
  { value: "newest", label: "Newest" },
  { value: "value", label: "Value (high → low)" },
  { value: "relevance", label: "Relevance" },
  { value: "emd", label: "EMD (high → low)" },
] as const;

/** URL state for the Explorer (nuqs) — shareable, back-button friendly. */
export const filterParsers = {
  tab: parseAsStringLiteral(TABS).withDefault("live"),
  q: parseAsString.withDefault(""),
  exclude: parseAsArrayOf(parseAsString).withDefault([]),
  state: parseAsArrayOf(parseAsString).withDefault([]),
  portal: parseAsArrayOf(parseAsString).withDefault([]),
  buyer: parseAsArrayOf(parseAsString).withDefault([]),
  category: parseAsArrayOf(parseAsString).withDefault([]),
  status: parseAsArrayOf(parseAsString).withDefault([]),
  tender_type: parseAsArrayOf(parseAsString).withDefault([]),
  min_value: parseAsFloat,
  max_value: parseAsFloat,
  min_emd: parseAsFloat,
  max_emd: parseAsFloat,
  relevance_min: parseAsInteger,
  deadline_from: parseAsString,
  deadline_to: parseAsString,
  published_from: parseAsString,
  published_to: parseAsString,
  gem: parseAsBoolean,
  msme_exempt: parseAsBoolean,
  startup_exempt: parseAsBoolean,
  surety_bond: parseAsBoolean,
  tracked: parseAsBoolean,
  has_corrigendum: parseAsBoolean,
  has_results: parseAsBoolean,
  sort: parseAsString.withDefault("deadline"),
  view: parseAsStringLiteral(VIEWS).withDefault("table"),
};

export function useTenderFilters() {
  return useQueryStates(filterParsers, { history: "replace" });
}

export type FilterState = ReturnType<typeof useTenderFilters>[0];

/** Filter keys only (no tab/sort/view) — used for chips, saved views and alerts. */
export const FILTER_KEYS = [
  "q",
  "exclude",
  "state",
  "portal",
  "buyer",
  "category",
  "status",
  "tender_type",
  "min_value",
  "max_value",
  "min_emd",
  "max_emd",
  "relevance_min",
  "deadline_from",
  "deadline_to",
  "published_from",
  "published_to",
  "gem",
  "msme_exempt",
  "startup_exempt",
  "surety_bond",
  "tracked",
  "has_corrigendum",
  "has_results",
] as const satisfies readonly (keyof FilterState)[];

export function toApiQuery(f: FilterState): Query {
  const out: Query = { tab: f.tab, sort: f.sort };
  for (const k of FILTER_KEYS) {
    const v = f[k];
    if (v === null || v === undefined || v === "" || (Array.isArray(v) && v.length === 0)) continue;
    out[k] = v as Query[string];
  }
  return out;
}

export function activeFilterCount(f: FilterState) {
  return FILTER_KEYS.filter((k) => {
    const v = f[k];
    return !(v === null || v === undefined || v === "" || (Array.isArray(v) && v.length === 0));
  }).length;
}

export const EMPTY_FILTERS = Object.fromEntries(FILTER_KEYS.map((k) => [k, null])) as Partial<Record<(typeof FILTER_KEYS)[number], null>>;
