"use client";

import { Clock, FlaskConical, Medal } from "lucide-react";
import { Badge, Tooltip } from "@/components/ui/primitives";
import { dateTime, daysLeft, FAMILY_LABELS, STAGE_LABELS } from "@/lib/format";
import { cn } from "@/lib/utils";

/** Deadline chip (§9): >7 days slate, 3–7 amber, <3 red, closed grey strikethrough. */
export function DeadlineChip({ iso, status, className }: { iso: string | null | undefined; status?: string; className?: string }) {
  if (!iso) return <span className="text-muted-foreground">—</span>;
  const d = daysLeft(iso)!;
  const closed = d < 0 || (status && status !== "open");
  let tone = "bg-muted text-foreground";
  let label: string;
  if (closed) {
    tone = "bg-muted text-muted-foreground line-through";
    label = d < 0 ? `${Math.abs(d)}d ago` : "Closed";
  } else if (d < 3) {
    tone = "bg-danger-soft text-danger-text";
    label = d === 0 ? "Today" : d === 1 ? "Tomorrow" : `${d} days`;
  } else if (d <= 7) {
    tone = "bg-warning-soft text-warning-text";
    label = `${d} days`;
  } else {
    label = `${d} days`;
  }
  return (
    <Tooltip content={dateTime(iso)}>
      <span
        tabIndex={0}
        className={cn("inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-xs font-medium whitespace-nowrap", tone, className)}
        aria-label={`Deadline ${dateTime(iso)}${closed ? " (closed)" : ""}`}
      >
        <Clock className="size-3" aria-hidden />
        {label}
      </span>
    </Tooltip>
  );
}

export function RelevanceBadge({
  score,
  aiRelevant,
  aiReason,
  className,
}: {
  score: number;
  aiRelevant?: boolean | null;
  aiReason?: string | null;
  className?: string;
}) {
  const rejected = aiRelevant === false;
  const tone = rejected
    ? "bg-muted text-muted-foreground line-through"
    : score >= 70
      ? "bg-primary text-primary-foreground"
      : score >= 40
        ? "bg-primary-soft text-primary-text"
        : "bg-muted text-muted-foreground";
  const byUser = aiReason?.startsWith("Marked by");
  const tip =
    aiRelevant === null || aiRelevant === undefined
      ? `Relevance ${score}/100 (keyword dictionary)`
      : `Relevance ${score}/100 · ${byUser ? "" : "AI check: "}${rejected ? "not relevant" : "relevant"}${aiReason ? ` — ${aiReason}` : ""}${rejected ? " · left out of alerts" : ""}`;
  return (
    <Tooltip content={tip}>
      <span
        tabIndex={0}
        className={cn("num inline-flex h-6 min-w-8 items-center justify-center rounded-md px-1 text-xs font-semibold", tone, className)}
        aria-label={`Relevance ${score} of 100${rejected ? ", marked not relevant" : ""}`}
      >
        {score}
      </span>
    </Tooltip>
  );
}

const STATUS_TONE: Record<string, "success" | "neutral" | "danger" | "info" | "warning"> = {
  open: "success",
  closed: "neutral",
  cancelled: "danger",
  awarded: "info",
  retendered: "warning",
};
export function StatusBadge({ status }: { status: string }) {
  return (
    <Badge tone={STATUS_TONE[status] ?? "neutral"} className="capitalize">
      {status}
    </Badge>
  );
}

const STAGE_TONE: Record<string, "success" | "neutral" | "danger" | "info" | "warning" | "primary"> = {
  identified: "neutral",
  reviewing: "info",
  go: "primary",
  no_go: "neutral",
  preparing: "warning",
  submitted: "primary",
  tech_eval: "info",
  fin_eval: "info",
  won: "success",
  lost: "danger",
  cancelled: "neutral",
};
export function StageBadge({ stage }: { stage: string }) {
  return <Badge tone={STAGE_TONE[stage] ?? "neutral"}>{STAGE_LABELS[stage] ?? stage}</Badge>;
}

const FAMILY_DOT: Record<string, string> = {
  gem: "bg-[var(--tp-series-1)]",
  cppp: "bg-[var(--tp-series-2)]",
  gepnic: "bg-[var(--tp-series-3)]",
  html_list: "bg-[var(--tp-series-4)]",
  manual: "bg-[var(--tp-series-5)]",
};
const STATE_SHORT: [RegExp, string][] = [
  [/^Uttar Pradesh\b/, "UP"],
  [/^Madhya Pradesh\b/, "MP"],
  [/^Himachal Pradesh\b/, "HP"],
  [/^Andhra Pradesh\b/, "AP"],
  [/^Arunachal Pradesh\b/, "Arunachal"],
];

/** "CPPP (eprocure.gov.in)" -> "CPPP", "Uttar Pradesh e-Tender" -> "UP e-Tender". Full name stays in the tooltip. */
export function shortPortalName(name: string): string {
  let n = name.replace(/\s*\([^)]*\)\s*$/, "").trim();
  for (const [re, abbr] of STATE_SHORT) n = n.replace(re, abbr);
  return n || name;
}

export function PortalChip({ name, family, className }: { name: string; family: string; className?: string }) {
  return (
    <span className={cn("inline-flex max-w-44 shrink-0 items-center gap-1.5 rounded-md border border-border px-1.5 py-0.5 text-xs font-medium", className)}>
      <span className={cn("size-2 shrink-0 rounded-full", FAMILY_DOT[family] ?? "bg-muted-foreground")} aria-hidden />
      <span className="truncate" title={`${name} (${FAMILY_LABELS[family] ?? family})`}>
        {shortPortalName(name)}
      </span>
    </span>
  );
}

export function RankMedal({ rank }: { rank: number | null | undefined }) {
  if (!rank) return <span className="text-xs text-muted-foreground">—</span>;
  const color = rank === 1 ? "text-rank-1" : rank === 2 ? "text-rank-2" : rank === 3 ? "text-rank-3" : "text-muted-foreground";
  return (
    <span className={cn("inline-flex items-center gap-1 font-semibold", color)} aria-label={`Rank L${rank}`}>
      {rank <= 3 && <Medal className="size-4" aria-hidden />}
      <span className="num text-sm">L{rank}</span>
    </span>
  );
}

export function DemoBadge({ show = true }: { show?: boolean }) {
  if (!show) return null;
  return (
    <Tooltip content="Demo data (Phase 0) — not a real tender">
      <span tabIndex={0} className="inline-flex items-center gap-0.5 rounded bg-accent-soft px-1 text-[10px] font-bold tracking-wide text-warning-text">
        <FlaskConical className="size-2.5" aria-hidden />
        DEMO
      </span>
    </Tooltip>
  );
}

/** Highlight matched keywords inside a title. */
export function Highlight({ text, words }: { text: string; words: string[] }) {
  const ws = words.filter(Boolean);
  if (!ws.length) return <>{text}</>;
  const re = new RegExp(`(${ws.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi");
  return (
    <>
      {text.split(re).map((part, i) =>
        re.test(part) && i % 2 === 1 ? (
          <mark key={i} className="rounded bg-accent-soft px-0.5 text-foreground">
            {part}
          </mark>
        ) : (
          <span key={i}>{part}</span>
        ),
      )}
    </>
  );
}
