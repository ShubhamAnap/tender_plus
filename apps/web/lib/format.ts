/** India formatting (§9): ₹12,45,000 · ₹12.45 L · ₹3.2 Cr · 09 Dec 2026, 3:00 PM IST · "in 2 days". */

const TZ = "Asia/Kolkata";
let numberMode: "lakh" | "million" = "lakh";

export function setNumberMode(mode: "lakh" | "million") {
  numberMode = mode;
}

export function inr(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return new Intl.NumberFormat(numberMode === "lakh" ? "en-IN" : "en-US", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(value);
}

export function inrShort(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  const v = Math.abs(value);
  const sign = value < 0 ? "-" : "";
  const trim = (n: number) => n.toFixed(2).replace(/\.?0+$/, "");
  if (numberMode === "million") {
    if (v >= 1e9) return `${sign}₹${trim(v / 1e9)} B`;
    if (v >= 1e6) return `${sign}₹${trim(v / 1e6)} M`;
    if (v >= 1e3) return `${sign}₹${trim(v / 1e3)} K`;
    return inr(value);
  }
  if (v >= 1e7) return `${sign}₹${trim(v / 1e7)} Cr`;
  if (v >= 1e5) return `${sign}₹${trim(v / 1e5)} L`;
  return inr(value);
}

function parts(d: Date) {
  const f = new Intl.DateTimeFormat("en-GB", {
    timeZone: TZ,
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
  }).formatToParts(d);
  const get = (t: string) => f.find((p) => p.type === t)?.value ?? "";
  return { day: get("day"), month: get("month").slice(0, 3), year: get("year"), hour: get("hour"), minute: get("minute"), period: get("dayPeriod").toUpperCase() };
}

export function dateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const p = parts(new Date(iso));
  return `${p.day} ${p.month} ${p.year}, ${p.hour}:${p.minute} ${p.period} IST`;
}

export function dateOnly(iso: string | null | undefined): string {
  if (!iso) return "—";
  const p = parts(new Date(iso));
  return `${p.day} ${p.month} ${p.year}`;
}

/** YYYY-MM-DD of the IST calendar day. */
export function istDayKey(iso: string | Date): string {
  const d = typeof iso === "string" ? new Date(iso) : iso;
  return new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
}

export function daysLeft(iso: string | null | undefined, now = new Date()): number | null {
  if (!iso) return null;
  const a = new Date(istDayKey(iso) + "T00:00:00Z").getTime();
  const b = new Date(istDayKey(now) + "T00:00:00Z").getTime();
  return Math.round((a - b) / 86_400_000);
}

export function relative(iso: string | null | undefined, now = new Date()): string {
  if (!iso) return "—";
  const diff = new Date(iso).getTime() - now.getTime();
  const abs = Math.abs(diff);
  const rtf = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
  if (abs < 60_000) return "just now";
  if (abs < 3_600_000) return rtf.format(Math.round(diff / 60_000), "minute");
  if (abs < 86_400_000) return rtf.format(Math.round(diff / 3_600_000), "hour");
  if (abs < 30 * 86_400_000) return rtf.format(Math.round(diff / 86_400_000), "day");
  if (abs < 365 * 86_400_000) return rtf.format(Math.round(diff / (30 * 86_400_000)), "month");
  return rtf.format(Math.round(diff / (365 * 86_400_000)), "year");
}

export function pct(v: number | null | undefined, digits = 0): string {
  if (v === null || v === undefined) return "—";
  return `${(v * 100).toFixed(digits)}%`;
}

export function num(v: number | null | undefined): string {
  if (v === null || v === undefined) return "—";
  return new Intl.NumberFormat("en-IN").format(v);
}

export const STAGE_LABELS: Record<string, string> = {
  identified: "Identified",
  reviewing: "Reviewing",
  go: "Go",
  no_go: "No-go",
  preparing: "Preparing",
  submitted: "Submitted",
  tech_eval: "Tech eval",
  fin_eval: "Fin eval",
  won: "Won",
  lost: "Lost",
  cancelled: "Cancelled",
};

export const FAMILY_LABELS: Record<string, string> = {
  gem: "GeM",
  cppp: "CPPP",
  gepnic: "State NIC",
  html_list: "Agencies",
  tenderwizard: "Tenderwizard",
  manual: "Manual",
  apify: "Apify",
};

export const TENDER_TYPE_LABELS: Record<string, string> = {
  open: "Open",
  limited: "Limited",
  single: "Single",
  global: "Global",
  pac: "PAC",
};
