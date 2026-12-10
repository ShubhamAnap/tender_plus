"use client";

import type { PreviewOut, ProfileCreate, ProfileOut } from "@tenderpulse/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, Mail, MessageCircle, Plus, Send, Smartphone, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { DeadlineChip, Highlight, RelevanceBadge } from "@/components/tenders/chips";
import { Button } from "@/components/ui/button";
import { Field, Input, Label, NativeSelect } from "@/components/ui/input";
import { Badge, Card, CardContent, CardHeader, CardTitle, Checkbox, Segmented, Skeleton, Switch } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { inrShort, num } from "@/lib/format";
import { errMsg, useLookups } from "@/lib/hooks";
import { cn } from "@/lib/utils";

export const EMPTY_PROFILE: ProfileCreate = {
  name: "",
  include_keywords: [],
  exclude_keywords: [],
  match_mode: "any",
  states: [],
  portals: [],
  buyers: [],
  categories: [],
  min_value: null,
  max_value: null,
  max_emd: null,
  min_days_to_deadline: null,
  frequency: "daily_digest",
  channels: ["email", "in_app"],
  recipients: [],
  send_times: ["09:00", "17:00"],
  attach_documents: true,
  result_alerts: true,
  active: true,
};

export const FREQ_LABELS: Record<string, string> = { instant: "Instant", hourly: "Hourly", daily_digest: "Daily digest", weekly: "Weekly" };

export const CHANNELS = [
  { value: "email", label: "E-mail", icon: Mail, note: "" },
  { value: "in_app", label: "In-app", icon: Bell, note: "" },
  { value: "push", label: "Mobile push", icon: Smartphone, note: "With the mobile app (Phase 7)" },
  { value: "whatsapp", label: "WhatsApp", icon: MessageCircle, note: "Optional — never blocks e-mail or in-app alerts" },
] as const;

/** Map an Explorer query (from "Create alert from these filters") to a profile. */
export function profileFromExplorer(raw: string | null): Partial<ProfileCreate> {
  if (!raw) return {};
  try {
    const q = JSON.parse(raw) as Record<string, unknown>;
    const arr = (v: unknown) => (Array.isArray(v) ? v.map(String) : v ? [String(v)] : []);
    const words = typeof q.q === "string" ? q.q.split(/\s+(?=(?:[^"]*"[^"]*")*[^"]*$)/).filter(Boolean) : [];
    return {
      include_keywords: words.filter((w) => !w.startsWith("-")).map((w) => w.replace(/"/g, "")),
      exclude_keywords: [...arr(q.exclude), ...words.filter((w) => w.startsWith("-")).map((w) => w.slice(1))],
      states: arr(q.state),
      portals: arr(q.portal),
      buyers: arr(q.buyer),
      categories: arr(q.category),
      min_value: typeof q.min_value === "number" ? q.min_value : null,
      max_value: typeof q.max_value === "number" ? q.max_value : null,
      max_emd: typeof q.max_emd === "number" ? q.max_emd : null,
    };
  } catch {
    return {};
  }
}

function KeywordInput({ values, onChange, suggestions, tone, label, id }: { values: string[]; onChange: (v: string[]) => void; suggestions?: string[]; tone: "primary" | "danger"; label: string; id: string }) {
  const [v, setV] = useState("");
  const add = (w: string) => {
    const x = w.trim();
    if (x && !values.some((y) => y.toLowerCase() === x.toLowerCase())) onChange([...values, x]);
    setV("");
  };
  const sugg = (suggestions ?? []).filter((s) => !values.some((y) => y.toLowerCase() === s.toLowerCase()) && (!v || s.toLowerCase().includes(v.toLowerCase()))).slice(0, 10);
  return (
    <div className="flex flex-col gap-2">
      <div className={cn("flex min-h-10 flex-wrap items-center gap-1.5 rounded-[var(--radius-input)] border border-input bg-card px-2 py-1.5 focus-within:ring-2 focus-within:ring-ring")}>
        {values.map((w) => (
          <span key={w} className={cn("flex items-center gap-1 rounded-md px-1.5 py-0.5 text-sm", tone === "primary" ? "bg-primary-soft text-primary-text" : "bg-danger-soft text-danger-text")}>
            {w}
            <button type="button" aria-label={`Remove ${w}`} onClick={() => onChange(values.filter((x) => x !== w))}>
              <X className="size-3" />
            </button>
          </span>
        ))}
        <input
          id={id}
          aria-label={label}
          className="min-w-32 flex-1 bg-transparent text-sm outline-none"
          value={v}
          placeholder={values.length ? "" : "Type and press Enter"}
          onChange={(e) => setV(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === ",") {
              e.preventDefault();
              add(v);
            } else if (e.key === "Backspace" && !v && values.length) onChange(values.slice(0, -1));
          }}
          onBlur={() => v && add(v)}
        />
      </div>
      {sugg.length > 0 && (
        <div className="flex flex-wrap items-center gap-1">
          <span className="text-xs text-muted-foreground">Suggestions:</span>
          {sugg.map((s) => (
            <button key={s} type="button" onClick={() => add(s)} className="rounded-md border border-dashed border-border px-1.5 py-0.5 text-xs hover:border-primary hover:text-primary-text">
              + {s}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function MultiCheck({ options, values, onChange, name }: { options: { value: string; label: string }[]; values: string[]; onChange: (v: string[]) => void; name: string }) {
  return (
    <div className="grid grid-cols-2 gap-x-4 gap-y-1.5 sm:grid-cols-3">
      {options.map((o) => (
        <label key={o.value} className="flex items-center gap-2 text-sm">
          <Checkbox checked={values.includes(o.value)} onCheckedChange={(c) => onChange(c ? [...values, o.value] : values.filter((x) => x !== o.value))} aria-label={`${name}: ${o.label}`} />
          <span className="truncate">{o.label}</span>
        </label>
      ))}
    </div>
  );
}

function useDebounced<T>(value: T, ms = 500) {
  const [v, setV] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setV(value), ms);
    return () => clearTimeout(id);
  }, [value, ms]);
  return v;
}

function Preview({ p }: { p: ProfileCreate }) {
  const body = useDebounced(p);
  const q = useQuery({
    queryKey: ["alerts", "preview", body],
    queryFn: () => api.post<PreviewOut>("/alerts/preview", { ...body, name: body.name.trim() || "Preview" }),
    placeholderData: (prev) => prev,
    enabled: body.include_keywords.length > 0,
  });
  if (!p.include_keywords.length)
    return (
      <Card className="lg:sticky lg:top-20">
        <CardHeader>
          <CardTitle>Live preview</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-muted-foreground">Add a keyword to see how many tenders would match.</p>
        </CardContent>
      </Card>
    );
  return (
    <Card className="lg:sticky lg:top-20">
      <CardHeader>
        <CardTitle>Live preview</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {!q.data ? (
          <Skeleton className="h-20" />
        ) : (
          <div className="grid grid-cols-2 gap-3" aria-live="polite">
            <div className="rounded-[var(--radius-input)] bg-primary-soft p-3">
              <p className="num text-2xl font-semibold text-primary-text">{num(q.data.matches_7d)}</p>
              <p className="text-xs text-primary-text">tenders would match this week</p>
            </div>
            <div className="rounded-[var(--radius-input)] bg-muted p-3">
              <p className="num text-2xl font-semibold">{num(q.data.matches_open)}</p>
              <p className="text-xs text-muted-foreground">open tenders match today</p>
            </div>
          </div>
        )}
        <ul className={cn("flex flex-col divide-y divide-border", q.isFetching && "opacity-60")}>
          {q.data?.sample.map((t) => (
            <li key={t.id} className="flex items-start gap-2 py-2">
              <RelevanceBadge score={t.relevance_score} aiRelevant={t.ai_relevant} aiReason={t.ai_reason} />
              <div className="min-w-0 flex-1">
                <Link href={`/tenders/${t.id}`} target="_blank" className="line-clamp-2 text-sm font-medium hover:underline">
                  <Highlight text={t.title} words={p.include_keywords} />
                </Link>
                <p className="truncate text-xs text-muted-foreground">
                  {t.buyer?.name} · {inrShort(t.tender_value)}
                </p>
              </div>
              <DeadlineChip iso={t.bid_end_at} status={t.status} />
            </li>
          ))}
          {q.data && q.data.sample.length === 0 && <li className="py-4 text-center text-sm text-muted-foreground">No tenders match yet — try fewer filters.</li>}
        </ul>
      </CardContent>
    </Card>
  );
}

export function ProfileForm({ initial, existing }: { initial: ProfileCreate; existing?: ProfileOut }) {
  const router = useRouter();
  const qc = useQueryClient();
  const lookups = useLookups();
  const [p, setP] = useState<ProfileCreate>(initial);
  const [extraEmail, setExtraEmail] = useState("");
  const set = <K extends keyof ProfileCreate>(k: K, v: ProfileCreate[K]) => setP((x) => ({ ...x, [k]: v }));

  const save = useMutation({
    mutationFn: async (thenTest: boolean) => {
      const saved = existing ? await api.patch<ProfileOut>(`/alerts/profiles/${existing.id}`, p) : await api.post<ProfileOut>("/alerts/profiles", p);
      if (thenTest) {
        const r = await api.post<{ message: string }>(`/alerts/profiles/${saved.id}/test`);
        toast.success("Test e-mail sent", { description: `${r.message} — open Mailpit at localhost:8025` });
      }
      return saved;
    },
    onSuccess: (saved) => {
      toast.success(existing ? "Alert updated" : "Alert created");
      qc.invalidateQueries({ queryKey: ["alerts"] });
      if (!existing) router.replace(`/alerts/${saved.id}`);
    },
    onError: (e) => toast.error(errMsg(e)),
  });

  const users = lookups.data?.users ?? [];
  const portalOpts = useMemo(() => (lookups.data?.portals ?? []).map((x) => ({ value: String(x.code), label: String(x.name) })), [lookups.data]);
  const stateOpts = (lookups.data?.states ?? []).map((s) => ({ value: s, label: s }));
  const valid = p.name.trim().length > 0 && p.include_keywords.length > 0 && p.channels.length > 0;

  return (
    <form
      className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_24rem]"
      onSubmit={(e) => {
        e.preventDefault();
        if (valid) save.mutate(false);
      }}
    >
      <div className="flex flex-col gap-6">
        <Card>
          <CardHeader>
            <CardTitle>What to look for</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-5">
            <Field label="Alert name" htmlFor="name">
              <Input id="name" required value={p.name} onChange={(e) => set("name", e.target.value)} placeholder="e.g. Lithium batteries — UP & MP" />
            </Field>
            <div>
              <Label htmlFor="inc">Include keywords</Label>
              <KeywordInput id="inc" label="Include keywords" tone="primary" values={p.include_keywords} onChange={(v) => set("include_keywords", v)} suggestions={lookups.data?.keywords} />
            </div>
            <div>
              <Label htmlFor="exc">Exclude keywords</Label>
              <KeywordInput id="exc" label="Exclude keywords" tone="danger" values={p.exclude_keywords} onChange={(v) => set("exclude_keywords", v)} />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label>Match mode</Label>
              <Segmented
                label="Match mode"
                value={p.match_mode}
                onChange={(v) => set("match_mode", v)}
                options={[
                  { value: "any", label: "Any keyword" },
                  { value: "all", label: "All keywords" },
                  { value: "phrase", label: "Exact phrase" },
                ]}
              />
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Filters</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-5">
            <div>
              <Label>States</Label>
              <MultiCheck name="State" options={stateOpts} values={p.states} onChange={(v) => set("states", v)} />
            </div>
            <div>
              <Label>Portals</Label>
              <MultiCheck name="Portal" options={portalOpts} values={p.portals} onChange={(v) => set("portals", v)} />
            </div>
            <div>
              <Label>Category</Label>
              <MultiCheck name="Category" options={(lookups.data?.categories ?? []).map((c) => ({ value: c, label: c[0].toUpperCase() + c.slice(1) }))} values={p.categories} onChange={(v) => set("categories", v)} />
            </div>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Field label="Min value (₹)" htmlFor="minv">
                <Input id="minv" inputMode="numeric" value={p.min_value ?? ""} onChange={(e) => set("min_value", e.target.value ? Number(e.target.value.replace(/\D/g, "")) : null)} />
              </Field>
              <Field label="Max value (₹)" htmlFor="maxv">
                <Input id="maxv" inputMode="numeric" value={p.max_value ?? ""} onChange={(e) => set("max_value", e.target.value ? Number(e.target.value.replace(/\D/g, "")) : null)} />
              </Field>
              <Field label="Max EMD (₹)" htmlFor="maxe">
                <Input id="maxe" inputMode="numeric" value={p.max_emd ?? ""} onChange={(e) => set("max_emd", e.target.value ? Number(e.target.value.replace(/\D/g, "")) : null)} />
              </Field>
              <Field label="Min days to deadline" htmlFor="mind">
                <Input id="mind" inputMode="numeric" value={p.min_days_to_deadline ?? ""} onChange={(e) => set("min_days_to_deadline", e.target.value ? Number(e.target.value.replace(/\D/g, "")) : null)} />
              </Field>
            </div>
            {p.buyers.length > 0 && <p className="text-xs text-muted-foreground">Limited to {p.buyers.length} buyer(s) from the Explorer filters.</p>}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Delivery</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-5">
            <Field label="Frequency" htmlFor="freq">
              <NativeSelect id="freq" value={p.frequency} onChange={(e) => set("frequency", e.target.value as ProfileCreate["frequency"])} className="sm:w-64">
                {Object.entries(FREQ_LABELS).map(([k, l]) => (
                  <option key={k} value={k}>
                    {l}
                  </option>
                ))}
              </NativeSelect>
            </Field>
            {(p.frequency === "daily_digest" || p.frequency === "weekly") && (
              <div>
                <Label>Send times (IST)</Label>
                <p className="mb-2 text-xs text-muted-foreground">
                  {p.frequency === "weekly" ? "Weekly digests go out on Monday at the first time." : "The digest goes out at each time (up to 4 a day). A tender is never sent twice."}
                </p>
                <div className="flex flex-wrap items-center gap-2">
                  {(p.send_times ?? []).map((t, i) => (
                    <span key={i} className="flex items-center gap-1">
                      <Input
                        type="time"
                        step={900}
                        aria-label={`Send time ${i + 1}`}
                        className="w-32"
                        value={t}
                        onChange={(e) => set("send_times", (p.send_times ?? []).map((x, j) => (j === i ? e.target.value : x)))}
                      />
                      {(p.send_times ?? []).length > 1 && (
                        <Button type="button" variant="ghost" size="icon-sm" aria-label={`Remove send time ${i + 1}`} onClick={() => set("send_times", (p.send_times ?? []).filter((_, j) => j !== i))}>
                          <X />
                        </Button>
                      )}
                    </span>
                  ))}
                  {(p.send_times ?? []).length < 4 && (
                    <Button type="button" variant="secondary" size="sm" onClick={() => set("send_times", [...(p.send_times ?? []), "13:00"])}>
                      <Plus /> Add time
                    </Button>
                  )}
                </div>
              </div>
            )}
            <fieldset>
              <legend className="mb-2 text-sm font-medium">Channels</legend>
              <div className="grid gap-2 sm:grid-cols-2">
                {CHANNELS.map((c) => {
                  const on = p.channels.includes(c.value);
                  return (
                    <label key={c.value} className={cn("flex cursor-pointer items-start gap-3 rounded-[var(--radius-input)] border p-3", on ? "border-primary bg-primary-soft/50" : "border-border")}>
                      <Checkbox
                        checked={on}
                        onCheckedChange={(v) => set("channels", v ? [...p.channels, c.value] : p.channels.filter((x) => x !== c.value))}
                        aria-label={c.label}
                        className="mt-0.5"
                      />
                      <c.icon className="mt-0.5 size-4 text-muted-foreground" aria-hidden />
                      <span>
                        <span className="block text-sm font-medium">{c.label}</span>
                        {c.note && <span className="block text-xs text-muted-foreground">{c.note}</span>}
                      </span>
                    </label>
                  );
                })}
              </div>
            </fieldset>
            <div>
              <Label>Recipients</Label>
              <p className="mb-2 text-xs text-muted-foreground">You always receive your own alerts. Add teammates or outside e-mails.</p>
              <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                {users.map((u) => (
                  <label key={u.id} className="flex items-center gap-2 text-sm">
                    <Checkbox checked={p.recipients.includes(u.email)} onCheckedChange={(c) => set("recipients", c ? [...p.recipients, u.email] : p.recipients.filter((x) => x !== u.email))} aria-label={u.name} />
                    {u.name} <span className="truncate text-xs text-muted-foreground">{u.email}</span>
                  </label>
                ))}
              </div>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {p.recipients
                  .filter((r) => !users.some((u) => u.email === r))
                  .map((r) => (
                    <Badge key={r} tone="neutral" className="gap-1">
                      {r}
                      <button type="button" aria-label={`Remove ${r}`} onClick={() => set("recipients", p.recipients.filter((x) => x !== r))}>
                        <X className="size-3" />
                      </button>
                    </Badge>
                  ))}
              </div>
              <div className="mt-2 flex gap-2 sm:w-96">
                <Input type="email" placeholder="other@company.com" value={extraEmail} onChange={(e) => setExtraEmail(e.target.value)} aria-label="Add e-mail recipient" />
                <Button
                  type="button"
                  variant="secondary"
                  onClick={() => {
                    if (/^\S+@\S+\.\S+$/.test(extraEmail) && !p.recipients.includes(extraEmail)) set("recipients", [...p.recipients, extraEmail]);
                    setExtraEmail("");
                  }}
                >
                  Add
                </Button>
              </div>
            </div>
            <label className="flex items-start gap-3 text-sm">
              <Switch checked={p.attach_documents ?? true} onCheckedChange={(v) => set("attach_documents", v)} aria-label="Include document links" className="mt-0.5" />
              <span>
                <span className="block font-medium">Include document links</span>
                <span className="block text-xs text-muted-foreground">Each tender in the e-mail links its bid document and any corrigenda.</span>
              </span>
            </label>
            <label className="flex items-start gap-3 text-sm">
              <Switch checked={p.result_alerts ?? true} onCheckedChange={(v) => set("result_alerts", v)} aria-label="Result alerts" className="mt-0.5" />
              <span>
                <span className="block font-medium">Result alerts</span>
                <span className="block text-xs text-muted-foreground">Tell me when the result (winner, ranks, prices) is published for a tender this alert matches.</span>
              </span>
            </label>
            <label className="flex items-center gap-3 text-sm">
              <Switch checked={p.active} onCheckedChange={(v) => set("active", v)} aria-label="Alert active" /> Active
            </label>
          </CardContent>
        </Card>

        <div className="flex flex-wrap items-center gap-2">
          <Button type="submit" variant="primary" loading={save.isPending && !save.variables} disabled={!valid}>
            {existing ? "Save changes" : "Create alert"}
          </Button>
          <Button type="button" variant="secondary" onClick={() => save.mutate(true)} loading={save.isPending && save.variables === true} disabled={!valid}>
            <Send /> {existing ? "Save & send test e-mail" : "Create & send test e-mail"}
          </Button>
          <Button type="button" variant="ghost" onClick={() => router.push("/alerts")}>
            Cancel
          </Button>
          {!valid && <p className="text-xs text-muted-foreground">Needs a name, at least one keyword and one channel.</p>}
        </div>
      </div>
      <Preview p={p} />
    </form>
  );
}
