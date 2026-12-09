"use client";

/**
 * Chart kit (§9 + dataviz method):
 *  - categorical hues in fixed order from @tenderpulse/ui-tokens (validated light + dark), never cycled;
 *  - single series = brand teal; one y-axis only; thin marks, 4px rounded data ends, 2px gaps;
 *  - every chart has a tooltip, a legend when ≥2 series, and a Chart/Table toggle (contrast WARN → table view).
 */
import { chartSeries } from "@tenderpulse/ui-tokens";
import { BarChart3, Download, Table2 } from "lucide-react";
import { useTheme } from "next-themes";
import { useRef, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip as RTooltip,
  XAxis,
  YAxis,
  type TooltipProps,
} from "recharts";
import { Button } from "@/components/ui/button";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/overlays";
import { Card, CardContent, CardDescription, CardHeader, CardTitle, Segmented } from "@/components/ui/primitives";
import { cn } from "@/lib/utils";

export const BRAND = { light: "#0F766E", dark: "#2DD4BF" };

export function useChartColors() {
  const { resolvedTheme } = useTheme();
  const dark = resolvedTheme === "dark";
  return { series: dark ? chartSeries.dark : chartSeries.light, brand: dark ? BRAND.dark : BRAND.light, dark };
}

export type SeriesDef = { key: string; label: string };

export function Legend({ series, colors, className }: { series: SeriesDef[]; colors: readonly string[]; className?: string }) {
  if (series.length < 2) return null;
  return (
    <ul className={cn("flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground", className)} aria-label="Legend">
      {series.map((s, i) => (
        <li key={s.key} className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm" style={{ background: colors[i] }} aria-hidden />
          {s.label}
        </li>
      ))}
    </ul>
  );
}

export function ChartTooltip({
  active,
  payload,
  label,
  format = (v: number) => String(v),
  labelFormat,
}: TooltipProps<number, string> & { format?: (v: number) => string; labelFormat?: (l: string) => string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-[var(--radius-input)] border border-border bg-card px-3 py-2 text-xs shadow-lg">
      <p className="mb-1 font-medium text-foreground">{labelFormat ? labelFormat(String(label)) : label}</p>
      <ul className="space-y-0.5">
        {payload.map((p) => (
          <li key={String(p.dataKey)} className="flex items-center gap-2 text-muted-foreground">
            <span className="size-2 rounded-sm" style={{ background: p.color }} aria-hidden />
            <span className="flex-1">{p.name}</span>
            <span className="num font-medium text-foreground">{format(Number(p.value ?? 0))}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export type TableSpec = {
  columns: { key: string; label: string; numeric?: boolean; format?: (v: unknown) => string }[];
  rows: Record<string, unknown>[];
};

export function DataTable({ spec, caption }: { spec: TableSpec; caption: string }) {
  return (
    <div className="max-h-72 overflow-auto rounded-[var(--radius-input)] border border-border">
      <table className="w-full text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead className="sticky top-0 bg-muted text-xs text-muted-foreground">
          <tr>
            {spec.columns.map((c) => (
              <th key={c.key} scope="col" className={cn("px-3 py-2 font-medium", c.numeric ? "text-right" : "text-left")}>
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {spec.rows.map((r, i) => (
            <tr key={i} className="border-t border-border">
              {spec.columns.map((c) => (
                <td key={c.key} className={cn("px-3 py-1.5", c.numeric && "num text-right")}>
                  {c.format ? c.format(r[c.key]) : String(r[c.key] ?? "—")}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function slug(s: string) {
  return s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/(^-|-$)/g, "");
}

function saveBlob(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

/** CSV with a BOM so Excel opens ₹ and Hindi text correctly. */
export function downloadCsv(spec: TableSpec, title: string) {
  const esc = (v: unknown) => {
    const s = v === null || v === undefined ? "" : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const lines = [spec.columns.map((c) => esc(c.label)).join(","), ...spec.rows.map((r) => spec.columns.map((c) => esc(r[c.key])).join(","))];
  saveBlob(new Blob(["﻿" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" }), `${slug(title)}.csv`);
}

/** Rasterise the chart SVG to PNG, inlining computed colours (CSS variables don't survive serialisation). */
export async function downloadPng(container: HTMLElement | null, title: string) {
  const svg = container?.querySelector("svg.recharts-surface") as SVGSVGElement | null;
  if (!svg) return;
  const clone = svg.cloneNode(true) as SVGSVGElement;
  const src = svg.querySelectorAll("*");
  const dst = clone.querySelectorAll("*");
  src.forEach((el, i) => {
    const cs = getComputedStyle(el);
    const d = dst[i] as SVGElement;
    d.setAttribute("fill", cs.fill);
    d.setAttribute("stroke", cs.stroke);
    if (el.tagName === "text") d.setAttribute("style", `font: ${cs.fontSize} ${cs.fontFamily}`);
  });
  const { width, height } = svg.getBoundingClientRect();
  clone.setAttribute("width", String(width));
  clone.setAttribute("height", String(height));
  const bg = getComputedStyle(container!).backgroundColor || "#fff";
  const img = new Image();
  img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(new XMLSerializer().serializeToString(clone));
  await img.decode();
  const scale = 2;
  const canvas = document.createElement("canvas");
  canvas.width = width * scale;
  canvas.height = (height + 40) * scale;
  const ctx = canvas.getContext("2d")!;
  ctx.scale(scale, scale);
  ctx.fillStyle = bg === "rgba(0, 0, 0, 0)" ? "#ffffff" : bg;
  ctx.fillRect(0, 0, width, height + 40);
  ctx.fillStyle = getComputedStyle(container!).color;
  ctx.font = "600 14px Inter, sans-serif";
  ctx.fillText(title, 4, 18);
  ctx.drawImage(img, 0, 36, width, height);
  canvas.toBlob((b) => b && saveBlob(b, `${slug(title)}.png`), "image/png");
}

export function ChartCard({
  title,
  description,
  table,
  children,
  legend,
  className,
  height = 240,
  actions,
}: {
  title: string;
  description?: string;
  table: TableSpec;
  children: React.ReactNode;
  legend?: React.ReactNode;
  className?: string;
  height?: number;
  actions?: React.ReactNode;
}) {
  const [mode, setMode] = useState<"chart" | "table">("chart");
  const ref = useRef<HTMLDivElement>(null);
  return (
    <Card className={className} ref={ref}>
      <CardHeader className="flex flex-row items-start justify-between gap-3">
        <div className="min-w-0">
          <CardTitle>{title}</CardTitle>
          {description && <CardDescription>{description}</CardDescription>}
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {actions}
          <Menu>
            <MenuTrigger asChild>
              <Button variant="ghost" size="icon-sm" aria-label={`Download ${title}`} disabled={!table.rows.length}>
                <Download />
              </Button>
            </MenuTrigger>
            <MenuContent>
              <MenuItem onSelect={() => (mode === "chart" ? downloadPng(ref.current, title) : setMode("chart"))} disabled={mode !== "chart"}>
                PNG image
              </MenuItem>
              <MenuItem onSelect={() => downloadCsv(table, title)}>Excel (CSV)</MenuItem>
            </MenuContent>
          </Menu>
          <Segmented
            label={`${title} view`}
            value={mode}
            onChange={setMode}
            options={[
              { value: "chart", label: <BarChart3 className="size-3.5" aria-label="Chart" /> },
              { value: "table", label: <Table2 className="size-3.5" aria-label="Table" /> },
            ]}
          />
        </div>
      </CardHeader>
      <CardContent>
        {table.rows.length === 0 ? (
          <p className="flex items-center justify-center text-sm text-muted-foreground" style={{ height }}>
            No data for this selection
          </p>
        ) : mode === "chart" ? (
          <>
            <div style={{ height }} role="img" aria-label={`${title} chart. Switch to table view for values.`}>
              {children}
            </div>
            {legend && <div className="mt-3">{legend}</div>}
          </>
        ) : (
          <DataTable spec={table} caption={title} />
        )}
      </CardContent>
    </Card>
  );
}

const axisProps = { tickLine: false, axisLine: false, fontSize: 12 } as const;

/** Vertical bars, optionally stacked. One y-axis. */
export function BarsChart({
  data,
  xKey,
  series,
  stacked,
  format,
  xFormat,
  single,
}: {
  data: Record<string, unknown>[];
  xKey: string;
  series: SeriesDef[];
  stacked?: boolean;
  format?: (v: number) => string;
  xFormat?: (v: string) => string;
  single?: boolean;
}) {
  const { series: colors, brand } = useChartColors();
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} margin={{ top: 4, right: 4, left: 0, bottom: 0 }} barCategoryGap="20%">
        <CartesianGrid vertical={false} strokeDasharray="0" />
        <XAxis dataKey={xKey} {...axisProps} tickFormatter={xFormat} minTickGap={8} />
        <YAxis {...axisProps} width={56} tickFormatter={format} allowDecimals={false} />
        <RTooltip content={<ChartTooltip format={format} labelFormat={xFormat} />} cursor={{ fill: "var(--tp-muted)" }} />
        {series.map((s, i) => (
          <Bar
            key={s.key}
            dataKey={s.key}
            name={s.label}
            stackId={stacked ? "a" : undefined}
            fill={single ? brand : colors[i]}
            stroke="var(--tp-card)"
            strokeWidth={stacked ? 1 : 0}
            radius={!stacked || i === series.length - 1 ? [4, 4, 0, 0] : 0}
            maxBarSize={36}
          />
        ))}
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Horizontal ranked bars, single series in brand colour. */
export function HBarsChart({
  data,
  labelKey,
  valueKey,
  valueLabel,
  format,
}: {
  data: Record<string, unknown>[];
  labelKey: string;
  valueKey: string;
  valueLabel: string;
  format?: (v: number) => string;
}) {
  const { brand } = useChartColors();
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} layout="vertical" margin={{ top: 0, right: 8, left: 0, bottom: 0 }} barCategoryGap="18%">
        <CartesianGrid horizontal={false} />
        <XAxis type="number" {...axisProps} tickFormatter={format} />
        <YAxis type="category" dataKey={labelKey} {...axisProps} width={120} tick={{ fontSize: 12 }} />
        <RTooltip content={<ChartTooltip format={format} />} cursor={{ fill: "var(--tp-muted)" }} />
        <Bar dataKey={valueKey} name={valueLabel} fill={brand} radius={[0, 4, 4, 0]} maxBarSize={18} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function LinesChart({
  data,
  xKey,
  series,
  format,
  xFormat,
}: {
  data: Record<string, unknown>[];
  xKey: string;
  series: SeriesDef[];
  format?: (v: number) => string;
  xFormat?: (v: string) => string;
}) {
  const { series: colors, brand } = useChartColors();
  return (
    <ResponsiveContainer width="100%" height="100%">
      <LineChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
        <CartesianGrid vertical={false} />
        <XAxis dataKey={xKey} {...axisProps} tickFormatter={xFormat} minTickGap={8} />
        <YAxis {...axisProps} width={56} tickFormatter={format} allowDecimals={false} />
        <RTooltip content={<ChartTooltip format={format} labelFormat={xFormat} />} cursor={{ stroke: "var(--tp-border)" }} />
        {series.map((s, i) => (
          <Line
            key={s.key}
            dataKey={s.key}
            name={s.label}
            type="monotone"
            stroke={series.length === 1 ? brand : colors[i]}
            strokeWidth={2}
            dot={{ r: 3, strokeWidth: 2, stroke: "var(--tp-card)", fill: series.length === 1 ? brand : colors[i] }}
            activeDot={{ r: 5, strokeWidth: 2, stroke: "var(--tp-card)" }}
            connectNulls
          />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}

/** "2026-02" → "Feb 26", "2026-09-14" → "14 Sep". */
export function periodLabel(p: string) {
  const m = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const [y, mo, d] = p.split("-");
  if (!mo) return p;
  return d ? `${Number(d)} ${m[Number(mo) - 1]}` : `${m[Number(mo) - 1]} ${y.slice(2)}`;
}
