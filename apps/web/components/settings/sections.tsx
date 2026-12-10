"use client";

import type { AuditOut, Page, SettingOut, UserOut } from "@tenderpulse/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, ChevronRight, Copy, KeyRound, Lock, Mail, Plus, RefreshCw, Send, Trash2, Unplug, X } from "lucide-react";
import { useTheme } from "next-themes";
import { useEffect, useId, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Field, Input, Label, NativeSelect, Textarea } from "@/components/ui/input";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/overlays";
import { Avatar, Badge, Card, CardContent, CardDescription, CardHeader, CardTitle, Checkbox, Segmented, Skeleton, Switch } from "@/components/ui/primitives";
import { ErrorState, Forbidden, TableSkeleton } from "@/components/ui/states";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { dateTime, inr, relative } from "@/lib/format";
import { errMsg } from "@/lib/hooks";

type Dict = Record<string, unknown>;

function useMe() {
  const { user, setUser } = useAuth();
  const save = useMutation({
    mutationFn: (body: Dict) => api.patch<UserOut>("/auth/me", body),
    onSuccess: (u) => {
      setUser(u);
      toast.success("Saved");
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  return { user, save };
}

function useSetting<T extends Dict>(key: string) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["settings", key], queryFn: () => api.get<SettingOut>(`/settings/${key}`) });
  const save = useMutation({
    mutationFn: (body: Partial<T>) => api.patch<SettingOut>(`/settings/${key}`, body),
    onSuccess: (r) => {
      qc.setQueryData(["settings", key], r);
      toast.success("Settings saved");
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  return { q, value: q.data?.value as T | undefined, save };
}

function Section({ title, description, children, footer }: { title: string; description?: string; children: React.ReactNode; footer?: React.ReactNode }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        {description && <CardDescription>{description}</CardDescription>}
      </CardHeader>
      <CardContent className="flex flex-col gap-4">{children}</CardContent>
      {footer && <div className="flex justify-end gap-2 border-t border-border px-5 py-3">{footer}</div>}
    </Card>
  );
}

/** Splits "a, b; c" or pasted lines into separate trimmed terms. */
function splitTerms(text: string): string[] {
  return text.split(/[,;\n\r\t]+/).map((t) => t.trim()).filter(Boolean);
}

/** Adds new terms, skipping ones already present (case-insensitive). */
function mergeTerms(values: string[], add: string[]): string[] {
  const seen = new Set(values.map((x) => x.toLowerCase()));
  const out = [...values];
  for (const t of add) {
    if (!seen.has(t.toLowerCase())) {
      seen.add(t.toLowerCase());
      out.push(t);
    }
  }
  return out;
}

function ListEditor({ values, onChange, placeholder, label }: { values: string[]; onChange: (v: string[]) => void; placeholder: string; label: string }) {
  const [v, setV] = useState("");
  const [note, setNote] = useState("");
  const hintId = useId();
  const add = (text: string) => {
    const terms = splitTerms(text);
    if (!terms.length) return;
    const next = mergeTerms(values, terms);
    const added = next.length - values.length;
    const skipped = terms.length - added;
    setNote(terms.length > 1 || skipped ? `Added ${added}${skipped ? `, skipped ${skipped} already in the list` : ""}.` : "");
    if (added) onChange(next);
    setV("");
  };
  return (
    <div>
      <Label>{label}</Label>
      <div className="flex flex-wrap gap-1.5">
        {values.map((x) => (
          <Badge key={x} tone="neutral" className="h-auto max-w-full gap-1 whitespace-normal break-words py-0.5 text-left">
            <span className="min-w-0">{x}</span>
            <button type="button" className="shrink-0" aria-label={`Remove ${x}`} onClick={() => onChange(values.filter((y) => y !== x))}>
              <X className="size-3" />
            </button>
          </Badge>
        ))}
      </div>
      <div className="mt-2 flex max-w-md gap-2">
        <Input
          value={v}
          placeholder={placeholder}
          aria-label={`Add to ${label}`}
          aria-describedby={hintId}
          onChange={(e) => setV(e.target.value)}
          onPaste={(e) => {
            const text = e.clipboardData.getData("text");
            if (/[,;\n\t]/.test(text)) {
              e.preventDefault();
              add(v + text);
            }
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              add(v);
            }
          }}
        />
        <Button type="button" variant="secondary" onClick={() => add(v)}>
          Add
        </Button>
      </div>
      <p id={hintId} className="mt-1 text-xs text-muted-foreground" aria-live="polite">
        {note || "Add several at once by separating them with commas, or paste a list."}
      </p>
    </div>
  );
}

/** Synonyms box: keeps the typed text (so commas and spaces aren't eaten) and stores the parsed list. */
function SynonymsInput({ value, onChange, label }: { value: string[]; onChange: (v: string[]) => void; label: string }) {
  const [text, setText] = useState(value.join(", "));
  useEffect(() => {
    if (splitTerms(text).join("|") !== value.join("|")) setText(value.join(", "));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);
  return (
    <Input
      aria-label={label}
      value={text}
      onChange={(e) => {
        setText(e.target.value);
        onChange(mergeTerms([], splitTerms(e.target.value)));
      }}
      onBlur={() => setText(value.join(", "))}
    />
  );
}

/* ---------------- Profile ---------------- */

export function ProfileSection() {
  const { user, save } = useMe();
  const [form, setForm] = useState({ name: "", phone: "", timezone: "Asia/Kolkata", avatar_url: "" });
  const [pw, setPw] = useState({ current_password: "", new_password: "", repeat: "" });
  useEffect(() => {
    if (user) setForm({ name: user.name, phone: user.phone ?? "", timezone: user.timezone, avatar_url: user.avatar_url ?? "" });
  }, [user]);
  const change = useMutation({
    mutationFn: () => api.post("/auth/change-password", { current_password: pw.current_password, new_password: pw.new_password }),
    onSuccess: () => {
      toast.success("Password changed — other sessions were signed out");
      setPw({ current_password: "", new_password: "", repeat: "" });
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  if (!user) return <Skeleton className="h-64" />;
  return (
    <div className="flex flex-col gap-6">
      <Section title="Profile" footer={<Button variant="primary" loading={save.isPending} onClick={() => save.mutate({ ...form, phone: form.phone || null, avatar_url: form.avatar_url || null })}>Save profile</Button>}>
        <div className="flex items-center gap-4">
          <Avatar name={form.name} src={form.avatar_url || null} className="size-14 text-lg" />
          <div>
            <p className="font-medium">{user.email}</p>
            <p className="text-sm text-muted-foreground">
              <span className="capitalize">{user.role}</span> · last sign-in {user.last_login_at ? relative(user.last_login_at) : "—"}
            </p>
          </div>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Name" htmlFor="pn">
            <Input id="pn" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </Field>
          <Field label="Phone (for optional WhatsApp alerts)" htmlFor="pp">
            <Input id="pp" type="tel" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} placeholder="+91 98xxxxxxx" />
          </Field>
          <Field label="Timezone" htmlFor="ptz">
            <NativeSelect id="ptz" value={form.timezone} onChange={(e) => setForm({ ...form, timezone: e.target.value })}>
              <option value="Asia/Kolkata">India (IST, UTC+5:30)</option>
              <option value="Asia/Dubai">Dubai (UTC+4)</option>
              <option value="Europe/London">London</option>
              <option value="UTC">UTC</option>
            </NativeSelect>
          </Field>
          <Field label="Avatar image URL" htmlFor="pav">
            <Input id="pav" type="url" value={form.avatar_url} onChange={(e) => setForm({ ...form, avatar_url: e.target.value })} />
          </Field>
        </div>
      </Section>
      <Section
        title="Password"
        description="At least 8 characters. Changing it signs you out everywhere else."
        footer={
          <Button
            variant="primary"
            loading={change.isPending}
            disabled={!pw.current_password || pw.new_password.length < 8 || pw.new_password !== pw.repeat}
            onClick={() => change.mutate()}
          >
            <Lock /> Change password
          </Button>
        }
      >
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Current password" htmlFor="cp">
            <Input id="cp" type="password" autoComplete="current-password" value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} />
          </Field>
          <Field label="New password" htmlFor="np">
            <Input id="np" type="password" autoComplete="new-password" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} />
          </Field>
          <Field label="Repeat new password" htmlFor="rp" error={pw.repeat && pw.repeat !== pw.new_password ? "Doesn't match" : undefined}>
            <Input id="rp" type="password" autoComplete="new-password" value={pw.repeat} onChange={(e) => setPw({ ...pw, repeat: e.target.value })} />
          </Field>
        </div>
      </Section>
      <Section title="Two-factor authentication" description="TOTP (authenticator app) arrives in a later phase.">
        <p className="flex items-center gap-2 text-sm text-muted-foreground">
          <KeyRound className="size-4" aria-hidden /> Not available yet.
        </p>
      </Section>
    </div>
  );
}

/* ---------------- Notifications ---------------- */

type NotifPrefs = {
  email: boolean;
  in_app: boolean;
  whatsapp: boolean;
  push: boolean;
  digest_time: string;
  send_times: string[];
  quiet_hours: { from: string; to: string };
  reminder_days: number[];
  corrigendum_alerts: boolean;
  result_alerts: boolean;
};

export function NotificationsSection() {
  const { user, save } = useMe();
  const [p, setP] = useState<NotifPrefs | null>(null);
  useEffect(() => {
    if (!user) return;
    const n = user.notification_prefs as Partial<NotifPrefs>;
    setP({
      email: n.email ?? true,
      in_app: n.in_app ?? true,
      whatsapp: n.whatsapp ?? false,
      push: n.push ?? false,
      digest_time: n.digest_time ?? "08:00",
      send_times: n.send_times ?? [],
      quiet_hours: n.quiet_hours ?? { from: "21:00", to: "07:00" },
      reminder_days: n.reminder_days ?? [7, 3, 1],
      corrigendum_alerts: n.corrigendum_alerts ?? true,
      result_alerts: n.result_alerts ?? true,
    });
  }, [user]);
  if (!p) return <Skeleton className="h-64" />;
  const toggle = (k: keyof NotifPrefs, label: string, hint?: string) => (
    <div className="flex items-center justify-between gap-4">
      <div>
        <p className="text-sm font-medium">{label}</p>
        {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
      </div>
      <Switch checked={p[k] as boolean} onCheckedChange={(v) => setP({ ...p, [k]: v })} aria-label={label} />
    </div>
  );
  return (
    <Section title="Notifications" description="How and when TenderPulse contacts you." footer={<Button variant="primary" loading={save.isPending} onClick={() => save.mutate({ notification_prefs: p })}>Save notifications</Button>}>
      <fieldset className="flex flex-col gap-3">
        <legend className="mb-1 text-sm font-semibold">Channels</legend>
        {toggle("email", "E-mail")}
        {toggle("in_app", "In-app feed (bell icon)")}
        {toggle("whatsapp", "WhatsApp (optional)", "Sent alongside e-mail when an integration is configured. If WhatsApp fails or is off, e-mail and in-app alerts still go out on time.")}
        {toggle("push", "Mobile push", "Available with the mobile app (Phase 7)")}
      </fieldset>
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Daily digest time (IST)" htmlFor="dt">
          <Input id="dt" type="time" value={p.digest_time} onChange={(e) => setP({ ...p, digest_time: e.target.value })} />
        </Field>
        <Field label="Quiet hours from" htmlFor="qf">
          <Input id="qf" type="time" value={p.quiet_hours.from} onChange={(e) => setP({ ...p, quiet_hours: { ...p.quiet_hours, from: e.target.value } })} />
        </Field>
        <Field label="Quiet hours to" htmlFor="qt">
          <Input id="qt" type="time" value={p.quiet_hours.to} onChange={(e) => setP({ ...p, quiet_hours: { ...p.quiet_hours, to: e.target.value } })} />
        </Field>
      </div>
      <div>
        <Label>Extra send times (up to 4 a day)</Label>
        <div className="flex flex-wrap items-center gap-2">
          {p.send_times.map((t, i) => (
            <span key={i} className="flex items-center gap-1">
              <Input type="time" aria-label={`Send time ${i + 1}`} className="w-32" value={t} onChange={(e) => setP({ ...p, send_times: p.send_times.map((x, j) => (j === i ? e.target.value : x)) })} />
              <Button variant="ghost" size="icon-sm" aria-label={`Remove send time ${i + 1}`} onClick={() => setP({ ...p, send_times: p.send_times.filter((_, j) => j !== i) })}>
                <X />
              </Button>
            </span>
          ))}
          {p.send_times.length < 4 && (
            <Button variant="secondary" size="sm" onClick={() => setP({ ...p, send_times: [...p.send_times, "13:00"] })}>
              <Plus /> Add time
            </Button>
          )}
        </div>
      </div>
      <fieldset>
        <legend className="mb-2 text-sm font-semibold">Deadline reminders for tracked bids</legend>
        <div className="flex gap-4">
          {[14, 7, 3, 1].map((d) => (
            <label key={d} className="flex items-center gap-2 text-sm">
              <Checkbox checked={p.reminder_days.includes(d)} onCheckedChange={(c) => setP({ ...p, reminder_days: (c ? [...p.reminder_days, d] : p.reminder_days.filter((x) => x !== d)).sort((a, b) => b - a) })} />
              {d} day{d > 1 ? "s" : ""} before
            </label>
          ))}
        </div>
      </fieldset>
      {toggle("corrigendum_alerts", "Corrigendum alerts", "When a tender you track or matched changes (dates, EMD, BOQ)")}
      {toggle("result_alerts", "Result alerts", "When results are published for tenders you track")}
    </Section>
  );
}

/* ---------------- Appearance ---------------- */

export function AppearanceSection() {
  const { user, save } = useMe();
  const { theme, setTheme } = useTheme();
  const prefs = (user?.preferences ?? {}) as Dict;
  const [p, setP] = useState({ density: "comfortable", default_view: "table", landing_page: "/dashboard", number_format: "lakh_crore" });
  useEffect(() => {
    if (user)
      setP({
        density: String(prefs.density ?? "comfortable"),
        default_view: String(prefs.default_view ?? "table"),
        landing_page: String(prefs.landing_page ?? "/dashboard"),
        number_format: String(prefs.number_format ?? "lakh_crore"),
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user]);
  return (
    <Section title="Appearance" footer={<Button variant="primary" loading={save.isPending} onClick={() => save.mutate({ preferences: { ...prefs, ...p }, theme })}>Save appearance</Button>}>
      <div className="flex flex-col gap-1.5">
        <Label>Theme</Label>
        <Segmented
          label="Theme"
          value={(theme ?? "system") as "light" | "dark" | "system"}
          onChange={setTheme}
          options={[
            { value: "light", label: "Light" },
            { value: "dark", label: "Dark" },
            { value: "system", label: "System" },
          ]}
        />
      </div>
      <div className="flex flex-col gap-1.5">
        <Label>Density</Label>
        <Segmented
          label="Density"
          value={p.density as "comfortable" | "compact"}
          onChange={(v) => setP({ ...p, density: v })}
          options={[
            { value: "comfortable", label: "Comfortable" },
            { value: "compact", label: "Compact" },
          ]}
        />
      </div>
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Default tender view" htmlFor="dv">
          <NativeSelect id="dv" value={p.default_view} onChange={(e) => setP({ ...p, default_view: e.target.value })}>
            <option value="table">Table</option>
            <option value="cards">Cards</option>
            <option value="calendar">Calendar</option>
          </NativeSelect>
        </Field>
        <Field label="Landing page" htmlFor="lp">
          <NativeSelect id="lp" value={p.landing_page} onChange={(e) => setP({ ...p, landing_page: e.target.value })}>
            <option value="/dashboard">Dashboard</option>
            <option value="/tenders">Tenders</option>
            <option value="/tracker">Bid Tracker</option>
          </NativeSelect>
        </Field>
        <Field label="Number format" htmlFor="nf" hint={p.number_format === "million" ? "₹1.25 M" : "₹12.5 L · ₹1.2 Cr"}>
          <NativeSelect id="nf" value={p.number_format} onChange={(e) => setP({ ...p, number_format: e.target.value })}>
            <option value="lakh_crore">Lakh / Crore</option>
            <option value="million">Million / Billion</option>
          </NativeSelect>
        </Field>
      </div>
    </Section>
  );
}

/* ---------------- Company ---------------- */

type Company = {
  company_name: string;
  turnover_per_year: { year: string; amount: number }[];
  years_in_business: number | null;
  msme_registered: boolean | null;
  certifications: string[];
  oem_authorisations: string[];
  product_categories: string[];
  past_project_values: number[];
  net_worth?: number | null;
  past_orders?: { title: string; buyer: string; value: number; year: number | null }[];
  registrations?: string[];
};

export function CompanySection({ canWrite }: { canWrite: boolean }) {
  const { q, value, save } = useSetting<Company>("company");
  const [c, setC] = useState<Company | null>(null);
  useEffect(() => {
    if (value) setC(structuredClone(value));
  }, [value]);
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (!c) return <Skeleton className="h-64" />;
  return (
    <Section
      title="Company profile"
      description="Used on each tender's Eligibility tab (“Can we bid?”) to check every pre-qualification criterion: turnover, net worth, years in business, similar orders, certificates, registrations, OEM authorisations and MSME status."
      footer={canWrite && <Button variant="primary" loading={save.isPending} onClick={() => save.mutate(c)}>Save company profile</Button>}
    >
      <fieldset disabled={!canWrite} className="flex flex-col gap-4">
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Company name" htmlFor="cn" className="sm:col-span-2">
            <Input id="cn" value={c.company_name} onChange={(e) => setC({ ...c, company_name: e.target.value })} />
          </Field>
          <Field label="Years in business" htmlFor="yb">
            <Input id="yb" inputMode="numeric" value={c.years_in_business ?? ""} onChange={(e) => setC({ ...c, years_in_business: e.target.value ? Number(e.target.value.replace(/\D/g, "")) : null })} />
          </Field>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label>MSME / Udyam registered?</Label>
          <p className="text-xs text-muted-foreground">Only yes/no is stored — not the Udyam number.</p>
          <Segmented
            label="MSME registered"
            value={c.msme_registered === null ? "unknown" : c.msme_registered ? "yes" : "no"}
            onChange={(v) => setC({ ...c, msme_registered: v === "unknown" ? null : v === "yes" })}
            options={[
              { value: "yes", label: "Yes" },
              { value: "no", label: "No" },
              { value: "unknown", label: "Not set" },
            ]}
          />
        </div>
        <div>
          <Label>Annual turnover</Label>
          <table className="w-full max-w-lg text-sm">
            <caption className="sr-only">Turnover per financial year</caption>
            <tbody>
              {c.turnover_per_year.map((t, i) => (
                <tr key={i}>
                  <td className="py-1 pr-2">
                    <Input aria-label={`Financial year ${i + 1}`} value={t.year} placeholder="2024-25" onChange={(e) => setC({ ...c, turnover_per_year: c.turnover_per_year.map((x, j) => (j === i ? { ...x, year: e.target.value } : x)) })} />
                  </td>
                  <td className="py-1 pr-2">
                    <Input
                      aria-label={`Turnover ${i + 1}`}
                      inputMode="numeric"
                      className="num"
                      value={t.amount || ""}
                      onChange={(e) => setC({ ...c, turnover_per_year: c.turnover_per_year.map((x, j) => (j === i ? { ...x, amount: Number(e.target.value.replace(/\D/g, "")) } : x)) })}
                    />
                  </td>
                  <td className="num w-28 py-1 text-xs text-muted-foreground">{inr(t.amount)}</td>
                  <td className="py-1">
                    <Button variant="ghost" size="icon-sm" aria-label={`Remove year ${i + 1}`} onClick={() => setC({ ...c, turnover_per_year: c.turnover_per_year.filter((_, j) => j !== i) })}>
                      <Trash2 />
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <Button variant="secondary" size="sm" className="mt-2" onClick={() => setC({ ...c, turnover_per_year: [...c.turnover_per_year, { year: "", amount: 0 }] })}>
            <Plus /> Add year
          </Button>
        </div>
        <Field label="Net worth (₹, latest audited)" htmlFor="nw" className="max-w-xs" hint={c.net_worth ? inr(c.net_worth) : undefined}>
          <Input id="nw" inputMode="numeric" className="num" value={c.net_worth ?? ""} onChange={(e) => setC({ ...c, net_worth: e.target.value ? Number(e.target.value.replace(/\D/g, "")) : null })} />
        </Field>
        <div>
          <Label>Completed orders</Label>
          <p className="mb-1 text-xs text-muted-foreground">For “similar work” criteria (e.g. 3 orders of 40% of the tender value in the last 7 years).</p>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <caption className="sr-only">Completed orders</caption>
              <thead className="text-xs text-muted-foreground">
                <tr>
                  <th scope="col" className="py-1 pr-2 text-left font-medium">Work / supply</th>
                  <th scope="col" className="py-1 pr-2 text-left font-medium">Buyer</th>
                  <th scope="col" className="w-36 py-1 pr-2 text-left font-medium">Value (₹)</th>
                  <th scope="col" className="w-24 py-1 pr-2 text-left font-medium">Year</th>
                  <th scope="col" className="w-10" />
                </tr>
              </thead>
              <tbody>
                {(c.past_orders ?? []).map((o, i) => {
                  const set = (patch: Partial<typeof o>) => setC({ ...c, past_orders: (c.past_orders ?? []).map((x, j) => (j === i ? { ...x, ...patch } : x)) });
                  return (
                    <tr key={i}>
                      <td className="py-1 pr-2">
                        <Input aria-label={`Order ${i + 1} work`} value={o.title} placeholder="Online UPS 20 kVA supply" onChange={(e) => set({ title: e.target.value })} />
                      </td>
                      <td className="py-1 pr-2">
                        <Input aria-label={`Order ${i + 1} buyer`} value={o.buyer} placeholder="UPPCL" onChange={(e) => set({ buyer: e.target.value })} />
                      </td>
                      <td className="py-1 pr-2">
                        <Input aria-label={`Order ${i + 1} value`} inputMode="numeric" className="num" value={o.value || ""} onChange={(e) => set({ value: Number(e.target.value.replace(/\D/g, "")) })} />
                      </td>
                      <td className="py-1 pr-2">
                        <Input aria-label={`Order ${i + 1} year`} inputMode="numeric" value={o.year ?? ""} placeholder="2025" onChange={(e) => set({ year: e.target.value ? Number(e.target.value.replace(/\D/g, "").slice(0, 4)) : null })} />
                      </td>
                      <td className="py-1">
                        <Button variant="ghost" size="icon-sm" aria-label={`Remove order ${i + 1}`} onClick={() => setC({ ...c, past_orders: (c.past_orders ?? []).filter((_, j) => j !== i) })}>
                          <Trash2 />
                        </Button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <Button variant="secondary" size="sm" className="mt-2" onClick={() => setC({ ...c, past_orders: [...(c.past_orders ?? []), { title: "", buyer: "", value: 0, year: null }] })}>
            <Plus /> Add order
          </Button>
        </div>
        <ListEditor label="Certifications" placeholder="ISO 9001, BIS, MNRE empanelment…" values={c.certifications} onChange={(v) => setC({ ...c, certifications: v })} />
        <ListEditor label="Registrations" placeholder="GST, PAN, Udyam, NSIC, EPF, ESI, electrical licence…" values={c.registrations ?? []} onChange={(v) => setC({ ...c, registrations: v })} />
        <ListEditor label="OEM authorisations" placeholder="e.g. Exide, Luminous…" values={c.oem_authorisations} onChange={(v) => setC({ ...c, oem_authorisations: v })} />
        <ListEditor label="Product categories" placeholder="Online UPS, Li-ion batteries…" values={c.product_categories} onChange={(v) => setC({ ...c, product_categories: v })} />
      </fieldset>
    </Section>
  );
}

/* ---------------- Keywords dictionary ---------------- */

type Dictionary = { products: { term: string; synonyms: string[]; weight: number }[]; negative: string[] };

export function KeywordsSection({ canWrite }: { canWrite: boolean }) {
  const { q, value, save } = useSetting<Dictionary>("keywords");
  const [d, setD] = useState<Dictionary | null>(null);
  useEffect(() => {
    if (value) {
      const v = structuredClone(value);
      v.negative = mergeTerms([], v.negative.flatMap(splitTerms)); // older saves may hold "a, b, c" as one term
      setD(v);
    }
  }, [value]);
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (!d) return <Skeleton className="h-64" />;
  return (
    <Section
      title="Keyword dictionary"
      description="Drives the relevance score (0–100). Title matches count 2.2× the weight, description matches 1×; each negative term subtracts 40. Changes apply to newly scored tenders."
      footer={canWrite && <Button variant="primary" loading={save.isPending} onClick={() => save.mutate(d)}>Save dictionary</Button>}
    >
      <fieldset disabled={!canWrite} className="flex flex-col gap-3">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <caption className="sr-only">Product keywords</caption>
            <thead className="text-xs text-muted-foreground">
              <tr>
                <th scope="col" className="w-48 py-1.5 text-left font-medium">Product term</th>
                <th scope="col" className="py-1.5 text-left font-medium">Synonyms (comma separated)</th>
                <th scope="col" className="w-24 py-1.5 text-left font-medium">Weight</th>
                <th scope="col" className="w-10" />
              </tr>
            </thead>
            <tbody>
              {d.products.map((p, i) => (
                <tr key={i} className="border-t border-border">
                  <td className="py-1.5 pr-2">
                    <Input aria-label={`Term ${i + 1}`} value={p.term} onChange={(e) => setD({ ...d, products: d.products.map((x, j) => (j === i ? { ...x, term: e.target.value } : x)) })} />
                  </td>
                  <td className="py-1.5 pr-2">
                    <SynonymsInput label={`Synonyms for ${p.term}`} value={p.synonyms} onChange={(v) => setD({ ...d, products: d.products.map((x, j) => (j === i ? { ...x, synonyms: v } : x)) })} />
                  </td>
                  <td className="py-1.5 pr-2">
                    <Input aria-label={`Weight for ${p.term}`} type="number" min={0} max={50} value={p.weight} onChange={(e) => setD({ ...d, products: d.products.map((x, j) => (j === i ? { ...x, weight: Number(e.target.value) } : x)) })} />
                  </td>
                  <td>
                    <Button variant="ghost" size="icon-sm" aria-label={`Remove ${p.term}`} onClick={() => setD({ ...d, products: d.products.filter((_, j) => j !== i) })}>
                      <Trash2 />
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Button variant="secondary" size="sm" className="self-start" onClick={() => setD({ ...d, products: [...d.products, { term: "", synonyms: [], weight: 15 }] })}>
          <Plus /> Add product term
        </Button>
        <ListEditor label="Negative keywords" placeholder="e.g. housekeeping" values={d.negative} onChange={(v) => setD({ ...d, negative: v })} />
      </fieldset>
    </Section>
  );
}

/* ---------------- Team ---------------- */

export function TeamSection() {
  const qc = useQueryClient();
  const { user: me } = useAuth();
  const q = useQuery({ queryKey: ["users"], queryFn: () => api.get<UserOut[]>("/users") });
  const [invite, setInvite] = useState(false);
  const [form, setForm] = useState({ name: "", email: "", role: "analyst" });
  const update = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Dict }) => api.patch(`/users/${id}`, body),
    onSuccess: () => (toast.success("User updated"), qc.invalidateQueries({ queryKey: ["users"] }), qc.invalidateQueries({ queryKey: ["lookups"] })),
    onError: (e) => toast.error(errMsg(e)),
  });
  const create = useMutation({
    mutationFn: () => api.post("/users", form),
    onSuccess: () => {
      toast.success("User added", { description: `Ask ${form.email} to use “Forgot password” on the sign-in page to set a password.` });
      qc.invalidateQueries({ queryKey: ["users"] });
      qc.invalidateQueries({ queryKey: ["lookups"] });
      setInvite(false);
      setForm({ name: "", email: "", role: "analyst" });
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  return (
    <Section
      title="Team & roles"
      description="Admin: everything. Manager: settings, sources, merges. Analyst: work with tenders, alerts, tracker. Viewer: read-only."
      footer={
        <Button variant="primary" onClick={() => setInvite(true)}>
          <Plus /> Add user
        </Button>
      }
    >
      {!q.data ? (
        <TableSkeleton rows={4} cols={4} />
      ) : (
        <table className="w-full text-sm">
          <caption className="sr-only">Team members</caption>
          <thead className="text-xs text-muted-foreground">
            <tr>
              <th scope="col" className="py-1.5 text-left font-medium">User</th>
              <th scope="col" className="py-1.5 text-left font-medium">Role</th>
              <th scope="col" className="py-1.5 text-left font-medium">Last sign-in</th>
              <th scope="col" className="py-1.5 text-left font-medium">Active</th>
            </tr>
          </thead>
          <tbody>
            {q.data.map((u) => (
              <tr key={u.id} className="border-t border-border">
                <td className="py-2">
                  <span className="flex items-center gap-2">
                    <Avatar name={u.name} src={u.avatar_url} className="size-7 text-xs" />
                    <span>
                      <span className="block font-medium">
                        {u.name} {u.id === me?.id && <span className="text-xs text-muted-foreground">(you)</span>}
                      </span>
                      <span className="text-xs text-muted-foreground">{u.email}</span>
                    </span>
                  </span>
                </td>
                <td className="py-2">
                  <NativeSelect aria-label={`Role for ${u.name}`} className="h-8 w-32 text-sm" value={u.role} disabled={u.id === me?.id} onChange={(e) => update.mutate({ id: u.id, body: { role: e.target.value } })}>
                    <option value="admin">Admin</option>
                    <option value="manager">Manager</option>
                    <option value="analyst">Analyst</option>
                    <option value="viewer">Viewer</option>
                  </NativeSelect>
                </td>
                <td className="py-2 text-xs text-muted-foreground">{u.last_login_at ? relative(u.last_login_at) : "Never"}</td>
                <td className="py-2">
                  <Switch checked={u.is_active} disabled={u.id === me?.id} onCheckedChange={(v) => update.mutate({ id: u.id, body: { is_active: v } })} aria-label={`${u.name} active`} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <Dialog open={invite} onOpenChange={setInvite}>
        <DialogContent title="Add user" description="They set their own password via “Forgot password”.">
          <div className="flex flex-col gap-3">
            <Field label="Name" htmlFor="un">
              <Input id="un" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            </Field>
            <Field label="Work e-mail" htmlFor="ue">
              <Input id="ue" type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
            </Field>
            <Field label="Role" htmlFor="ur">
              <NativeSelect id="ur" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
                <option value="admin">Admin</option>
                <option value="manager">Manager</option>
                <option value="analyst">Analyst</option>
                <option value="viewer">Viewer</option>
              </NativeSelect>
            </Field>
          </div>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setInvite(false)}>
              Cancel
            </Button>
            <Button variant="primary" onClick={() => create.mutate()} loading={create.isPending} disabled={!form.name || !/^\S+@\S+\.\S+$/.test(form.email)}>
              Add user
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Section>
  );
}

/* ---------------- Integrations ---------------- */

type Integrations = Record<string, string | number | boolean | null>;
const SECRET = new Set(["smtp_password", "anthropic_api_key", "openai_api_key", "apify_token", "whatsapp_api_key", "google_client_secret"]);
const READ_ONLY = new Set(["mail_via", "mail_from_effective", "google_connected", "google_redirect_uri", "google_email", "google_refresh_token", "ai_spent_month_inr", "ai_calls_month"]);

const MAIL_VIA: Record<string, { label: string; tone: "success" | "info" | "warning" }> = {
  gmail_app: { label: "Gmail (connected here)", tone: "success" },
  gmail_server: { label: "Gmail (server settings)", tone: "success" },
  smtp_app: { label: "Your SMTP server", tone: "info" },
  smtp_server: { label: "Not set up: server default", tone: "warning" },
};

function CopyField({ id, value }: { id: string; value: string }) {
  return (
    <div className="flex gap-2">
      <Input id={id} readOnly value={value} className="font-mono text-sm" onFocus={(e) => e.currentTarget.select()} />
      <Button
        variant="secondary"
        size="icon"
        aria-label="Copy"
        onClick={() => navigator.clipboard.writeText(value).then(() => toast.success("Copied"))}
      >
        <Copy />
      </Button>
    </div>
  );
}

function GmailConnect({ v, setV, value }: { v: Integrations; setV: (x: Integrations) => void; value: Integrations }) {
  const qc = useQueryClient();
  const connected = Boolean(value.google_connected);
  const connect = useMutation({
    mutationFn: async () => {
      const patch: Dict = {};
      if (v.google_client_id !== value.google_client_id) patch.google_client_id = String(v.google_client_id ?? "").trim();
      if (v.google_client_secret !== value.google_client_secret) patch.google_client_secret = String(v.google_client_secret ?? "").trim();
      if (Object.keys(patch).length) await api.patch(`/settings/integrations`, patch);
      return api.post<{ url: string }>("/settings/integrations/google/connect");
    },
    onSuccess: (r) => window.location.assign(r.url),
    onError: (e) => toast.error("Could not start Gmail sign-in", { description: errMsg(e) }),
  });
  const disconnect = useMutation({
    mutationFn: () => api.post("/settings/integrations/google/disconnect"),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["settings", "integrations"] });
      toast.success("Gmail disconnected");
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const canConnect = Boolean(String(v.google_client_id ?? "").trim()) && Boolean(value.google_client_secret_set || String(v.google_client_secret ?? "").trim());

  if (connected) {
    return (
      <div className="flex flex-col gap-3 rounded-[var(--radius-card)] border border-border bg-muted/40 p-4 sm:flex-row sm:items-center">
        <div className="flex min-w-0 flex-1 items-center gap-3">
          <span className="grid size-10 shrink-0 place-items-center rounded-full bg-success-soft text-success-text">
            <CheckCircle2 className="size-5" />
          </span>
          <div className="min-w-0">
            <p className="font-medium">Gmail connected</p>
            <p className="truncate text-sm text-muted-foreground">
              Sending as <span className="text-foreground">{String(value.google_email || "your Google account")}</span>
            </p>
          </div>
        </div>
        <div className="flex gap-2">
          <Button variant="secondary" size="sm" loading={connect.isPending} onClick={() => connect.mutate()}>
            <RefreshCw /> Reconnect
          </Button>
          <Button variant="ghost" size="sm" loading={disconnect.isPending} onClick={() => disconnect.mutate()}>
            <Unplug /> Disconnect
          </Button>
        </div>
      </div>
    );
  }

  return (
    <div className="rounded-[var(--radius-card)] border border-border p-4">
      <div className="mb-4 flex items-center gap-3">
        <span className="grid size-10 shrink-0 place-items-center rounded-full bg-primary-soft text-primary-text">
          <Mail className="size-5" />
        </span>
        <div>
          <p className="font-medium">Connect Gmail</p>
          <p className="text-sm text-muted-foreground">Send from your Gmail or Google Workspace account. One-time setup, about 5 minutes.</p>
        </div>
      </div>
      <ol className="flex flex-col gap-4 text-sm">
        <li className="flex gap-3">
          <StepNo n={1} />
          <div className="min-w-0 flex-1">
            <p className="font-medium">Create a Google OAuth client</p>
            <p className="mt-0.5 text-muted-foreground">
              In Google Cloud: create a project, enable the{" "}
              <a className="text-primary-text underline-offset-4 hover:underline" href="https://console.cloud.google.com/apis/library/gmail.googleapis.com" target="_blank" rel="noreferrer">
                Gmail API
              </a>
              , set the consent screen audience to <b>External</b> and click <b>Publish app</b>, then go to{" "}
              <a className="text-primary-text underline-offset-4 hover:underline" href="https://console.cloud.google.com/auth/clients" target="_blank" rel="noreferrer">
                Clients → Create client
              </a>{" "}
              and choose <b>Web application</b>.
            </p>
          </div>
        </li>
        <li className="flex gap-3">
          <StepNo n={2} />
          <div className="min-w-0 flex-1">
            <Label htmlFor="g-redirect">Paste this as the “Authorised redirect URI”</Label>
            <CopyField id="g-redirect" value={String(value.google_redirect_uri ?? "")} />
          </div>
        </li>
        <li className="flex gap-3">
          <StepNo n={3} />
          <div className="grid min-w-0 flex-1 gap-3 sm:grid-cols-2">
            <Field label="Client ID" htmlFor="g-cid">
              <Input
                id="g-cid"
                autoComplete="off"
                spellCheck={false}
                placeholder="1234…apps.googleusercontent.com"
                value={String(v.google_client_id ?? "")}
                onChange={(e) => setV({ ...v, google_client_id: e.target.value })}
              />
            </Field>
            <Field label="Client secret" htmlFor="g-secret" hint={value.google_client_secret_set ? "Saved (encrypted). Leave it to keep it." : "Stored encrypted."}>
              <Input
                id="g-secret"
                type="password"
                autoComplete="new-password"
                placeholder="GOCSPX-…"
                value={String(v.google_client_secret ?? "")}
                onChange={(e) => setV({ ...v, google_client_secret: e.target.value })}
              />
            </Field>
          </div>
        </li>
        <li className="flex gap-3">
          <StepNo n={4} />
          <div className="flex-1">
            <Button variant="primary" loading={connect.isPending} disabled={!canConnect} onClick={() => connect.mutate()}>
              <Mail /> Connect Gmail
            </Button>
            <p className="mt-1.5 text-xs text-muted-foreground">
              Google asks you to sign in. If it says “Google hasn’t verified this app”, that is expected for your own app: choose Advanced → Continue.
            </p>
          </div>
        </li>
      </ol>
    </div>
  );
}

function StepNo({ n }: { n: number }) {
  return <span className="num grid size-6 shrink-0 place-items-center rounded-full bg-muted text-xs font-semibold text-muted-foreground">{n}</span>;
}

export function IntegrationsSection() {
  const { user } = useAuth();
  const { q, value, save } = useSetting<Integrations>("integrations");
  const [v, setV] = useState<Integrations>({});
  const [to, setTo] = useState(user?.email ?? "");
  useEffect(() => {
    if (value) setV({ ...value });
  }, [value]);
  // back from Google: ?gmail=connected | error&reason=…
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const result = params.get("gmail");
    if (!result) return;
    if (result === "connected") toast.success("Gmail connected", { description: "Send a test e-mail to check it." });
    else toast.error("Could not connect Gmail", { description: params.get("reason") ?? undefined, duration: 10000 });
    window.history.replaceState(null, "", `${window.location.pathname}?section=integrations`);
  }, []);
  const test = useMutation({
    mutationFn: () => api.post<{ message?: string }>("/settings/integrations/test-smtp", { to }),
    onSuccess: (r) => toast.success("Test e-mail sent", { description: r.message }),
    onError: (e) => toast.error("Test e-mail failed", { description: errMsg(e), duration: 10000 }),
  });
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (!value) return <Skeleton className="h-64" />;
  const field = (k: string, label: string, opts: { type?: string; hint?: string; placeholder?: string } = {}) => (
    <Field label={label} htmlFor={`int-${k}`} hint={opts.hint ?? (SECRET.has(k) ? "Stored encrypted. Leave the masked value to keep it." : undefined)}>
      <Input
        id={`int-${k}`}
        name={`int-${k}`}
        type={opts.type ?? (SECRET.has(k) ? "password" : "text")}
        autoComplete={SECRET.has(k) ? "new-password" : "off"}
        placeholder={opts.placeholder}
        value={String(v[k] ?? "")}
        onChange={(e) => setV({ ...v, [k]: opts.type === "number" ? (e.target.value ? Number(e.target.value) : null) : e.target.value })}
      />
    </Field>
  );
  // only send fields that changed, so masked secrets are never echoed back as new values
  const changed = Object.fromEntries(Object.entries(v).filter(([k, x]) => !READ_ONLY.has(k) && !k.endsWith("_set") && x !== value[k]));
  const via = MAIL_VIA[String(value.mail_via)] ?? MAIL_VIA.smtp_server;
  return (
    <div className="flex flex-col gap-6">
      <Section title="E-mail" description="Alerts, deadline reminders, invites and password resets.">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
          <span className="text-muted-foreground">Sending via</span>
          <Badge tone={via.tone}>{via.label}</Badge>
          {value.mail_via !== "smtp_server" && (
            <span className="min-w-0 truncate text-muted-foreground">
              from <span className="text-foreground">{String(value.mail_from_effective ?? "")}</span>
            </span>
          )}
        </div>
        <GmailConnect v={v} setV={setV} value={value} />
        <div className="grid gap-4 sm:grid-cols-2">
          {field("mail_from", "From name and address", {
            placeholder: value.google_email ? `TenderPulse <${String(value.google_email)}>` : "TenderPulse <alerts@yourcompany.com>",
            hint: "Optional. With Gmail, use the connected address (or one of its aliases).",
          })}
        </div>
        <div className="flex max-w-md items-end gap-2">
          <Field label="Send a test e-mail to" htmlFor="tt" className="flex-1">
            <Input id="tt" type="email" value={to} onChange={(e) => setTo(e.target.value)} />
          </Field>
          <Button variant="secondary" onClick={() => test.mutate()} loading={test.isPending} disabled={!to}>
            <Send /> Send test
          </Button>
        </div>
        <details className="group rounded-[var(--radius-card)] border border-border" open={Boolean(value.smtp_host)}>
          <summary className="flex cursor-pointer list-none items-center gap-2 px-4 py-3 text-sm font-medium [&::-webkit-details-marker]:hidden">
            <ChevronRight className="size-4 transition-transform group-open:rotate-90" />
            Use your own SMTP server instead
            <span className="font-normal text-muted-foreground">(optional, takes priority over Gmail)</span>
          </summary>
          <div className="grid gap-4 border-t border-border p-4 sm:grid-cols-2">
            {field("smtp_host", "SMTP host", { placeholder: "smtp.example.com" })}
            {field("smtp_port", "Port", { type: "number", placeholder: "587" })}
            {field("smtp_user", "Username")}
            {field("smtp_password", "Password")}
          </div>
        </details>
      </Section>
      <Section
        title="AI document reading (OpenAI, paid)"
        description="Checks whether new keyword matches are really for you, and reads EMD, turnover, experience, dates, warranty and payment terms from tender documents with page references. Used only with a key, and stops for the month when the budget is spent."
      >
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
          <span className="text-muted-foreground">This month</span>
          <Badge tone={Number(value.ai_spent_month_inr ?? 0) >= Number(value.ai_monthly_budget_inr ?? 0) && Number(value.ai_monthly_budget_inr ?? 0) > 0 ? "warning" : "info"}>
            ₹{Number(value.ai_spent_month_inr ?? 0).toLocaleString("en-IN", { maximumFractionDigits: 2 })} of ₹
            {Number(value.ai_monthly_budget_inr ?? 0).toLocaleString("en-IN")}
          </Badge>
          <span className="text-muted-foreground">{Number(value.ai_calls_month ?? 0)} AI request(s)</span>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          {field("openai_api_key", "OpenAI API key", { hint: "From platform.openai.com → API keys. Stored encrypted." })}
          {field("openai_model", "Model", { placeholder: "gpt-4.1-mini", hint: "Any OpenAI chat model with structured (JSON schema) output." })}
          {field("ai_monthly_budget_inr", "Monthly budget (₹)", { type: "number", placeholder: "1000", hint: "0 switches AI off." })}
          <Field label="Read new tenders automatically" htmlFor="int-ai-auto" hint="Relevant open tenders, once their documents have been read.">
            <NativeSelect id="int-ai-auto" value={v.ai_auto_extract === false ? "no" : "yes"} onChange={(e) => setV({ ...v, ai_auto_extract: e.target.value === "yes" })}>
              <option value="yes">Yes</option>
              <option value="no">No — only when someone clicks “Extract with AI”</option>
            </NativeSelect>
          </Field>
          <Field label="AI relevance check" htmlFor="int-ai-rel" hint="A second opinion on keyword matches; tenders it rejects are left out of alerts (you can override on the tender).">
            <NativeSelect id="int-ai-rel" value={v.ai_relevance_check === false ? "no" : "yes"} onChange={(e) => setV({ ...v, ai_relevance_check: e.target.value === "yes" })}>
              <option value="yes">On</option>
              <option value="no">Off — keywords only</option>
            </NativeSelect>
          </Field>
        </div>
        <details className="group rounded-[var(--radius-card)] border border-border">
          <summary className="flex cursor-pointer list-none items-center gap-2 px-4 py-3 text-sm font-medium [&::-webkit-details-marker]:hidden">
            <ChevronRight className="size-4 transition-transform group-open:rotate-90" />
            Prices for the budget
            <span className="font-normal text-muted-foreground">(only for a model we don't know the price of)</span>
          </summary>
          <div className="grid gap-4 border-t border-border p-4 sm:grid-cols-3">
            {field("ai_price_in_usd_per_m", "USD per 1M input tokens", { type: "number", placeholder: "0.40" })}
            {field("ai_price_out_usd_per_m", "USD per 1M output tokens", { type: "number", placeholder: "1.60" })}
            {field("usd_inr", "₹ per USD", { type: "number", placeholder: "88" })}
          </div>
        </details>
      </Section>
      <Section
        title="Apify fallback for GeM (optional, paid)"
        description="Used only when you switch it on. Fallback runs the Apify actor when our own GeM fetch fails; “Apify only” replaces it. Max items caps each run and so the spend."
      >
        <div className="grid gap-4 sm:grid-cols-2">
          {field("apify_token", "Apify token", { hint: "From console.apify.com → Settings → Integrations. Stored encrypted." })}
          {field("apify_gem_actor", "Actor", { placeholder: "username/actor-name" })}
          <Field label="Mode" htmlFor="int-apify-mode">
            <NativeSelect id="int-apify-mode" value={String(v.apify_gem_mode ?? "off")} onChange={(e) => setV({ ...v, apify_gem_mode: e.target.value })}>
              <option value="off">Off</option>
              <option value="fallback">Fallback when our GeM fetch fails</option>
              <option value="only">Apify only</option>
            </NativeSelect>
          </Field>
          {field("apify_max_items", "Max items per run", { type: "number", placeholder: "200" })}
        </div>
        <Field
          label="Actor input (JSON, optional)"
          htmlFor="int-apify-input"
          hint="Leave empty to send {keywords, searchTerms, maxItems}. Use {{terms}} for your keyword list and {{max_items}} for the limit."
        >
          <Textarea
            id="int-apify-input"
            rows={3}
            className="font-mono text-xs"
            placeholder='{"searchKeywords": {{terms}}, "maxItems": {{max_items}}}'
            value={String(v.apify_gem_input ?? "")}
            onChange={(e) => setV({ ...v, apify_gem_input: e.target.value })}
          />
        </Field>
      </Section>
      <Section title="WhatsApp (optional)" description="Non-blocking: WhatsApp messages are queued separately. If this provider is slow, down or not configured, e-mail and in-app alerts are never delayed — failures are just logged as “skipped”.">
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Provider" htmlFor="int-wp">
            <NativeSelect id="int-wp" value={String(v.whatsapp_provider ?? "")} onChange={(e) => setV({ ...v, whatsapp_provider: e.target.value })}>
              <option value="">Off</option>
              <option value="gupshup">Gupshup</option>
              <option value="twilio">Twilio</option>
              <option value="meta">Meta Cloud API</option>
            </NativeSelect>
          </Field>
          {field("whatsapp_api_key", "API key")}
          {field("whatsapp_sender", "Sender number", { placeholder: "+91…" })}
        </div>
      </Section>
      <Section title="Webhook">
        {field("webhook_url", "Webhook URL", { type: "url", hint: "POSTs a JSON copy of every alert (optional)." })}
      </Section>
      <div className="flex justify-end">
        <Button variant="primary" loading={save.isPending} disabled={!Object.keys(changed).length} onClick={() => save.mutate(changed)}>
          Save integrations
        </Button>
      </div>
    </div>
  );
}

/* ---------------- Data & export ---------------- */

type DataExport = { default_columns: string[]; weekly_report_enabled: boolean; weekly_report_recipients: string[]; retention_days: number };
const EXPORT_COLUMNS = ["ref_no", "title", "buyer", "portal", "state", "district", "category", "tender_type", "tender_value", "emd_amount", "emd_exempt_msme", "startup_exempt", "surety_bond_allowed", "published_at", "bid_end_at", "status", "relevance_score", "tracked_stage", "source_url", "is_demo"];

export function DataSection({ canWrite }: { canWrite: boolean }) {
  const { q, value, save } = useSetting<DataExport>("data_export");
  const [d, setD] = useState<DataExport | null>(null);
  useEffect(() => {
    if (value) setD(structuredClone(value));
  }, [value]);
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (!d) return <Skeleton className="h-64" />;
  return (
    <Section title="Data & export" footer={canWrite && <Button variant="primary" loading={save.isPending} onClick={() => save.mutate(d)}>Save</Button>}>
      <fieldset disabled={!canWrite} className="flex flex-col gap-5">
        <div>
          <Label>Default Excel export columns</Label>
          <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-4">
            {EXPORT_COLUMNS.map((c) => (
              <label key={c} className="flex items-center gap-2 text-sm">
                <Checkbox checked={d.default_columns.includes(c)} onCheckedChange={(v) => setD({ ...d, default_columns: v ? [...d.default_columns, c] : d.default_columns.filter((x) => x !== c) })} />
                <span className="font-mono text-xs">{c}</span>
              </label>
            ))}
          </div>
        </div>
        <div className="flex items-center justify-between gap-4">
          <div>
            <p className="text-sm font-medium">Weekly Excel report by e-mail</p>
            <p className="text-xs text-muted-foreground">Every Monday 08:00 IST — new tenders, results and competitor wins.</p>
          </div>
          <Switch checked={d.weekly_report_enabled} onCheckedChange={(v) => setD({ ...d, weekly_report_enabled: v })} aria-label="Weekly report" />
        </div>
        {d.weekly_report_enabled && <ListEditor label="Report recipients" placeholder="name@company.com" values={d.weekly_report_recipients} onChange={(v) => setD({ ...d, weekly_report_recipients: v })} />}
        <Field label="Keep closed tenders for (days)" htmlFor="ret" hint="Results and tracked bids are always kept." className="sm:w-64">
          <Input id="ret" type="number" min={90} value={d.retention_days} onChange={(e) => setD({ ...d, retention_days: Number(e.target.value) })} />
        </Field>
      </fieldset>
    </Section>
  );
}

/* ---------------- Audit log ---------------- */

export function AuditSection() {
  const [action, setAction] = useState("");
  const [page, setPage] = useState(1);
  const q = useQuery({ queryKey: ["audit", action, page], queryFn: () => api.get<Page<AuditOut>>("/audit-log", { action, page, page_size: 50 }), placeholderData: (p) => p });
  if (q.error && (q.error as { status?: number }).status === 403) return <Forbidden />;
  return (
    <Section title="Audit log" description="Sign-ins, exports, settings changes, merges and result edits.">
      <Input className="max-w-xs" placeholder="Filter by action, e.g. export" value={action} onChange={(e) => (setAction(e.target.value), setPage(1))} aria-label="Filter by action" />
      {!q.data ? (
        <TableSkeleton rows={8} cols={4} />
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <caption className="sr-only">Audit log</caption>
              <thead className="text-xs text-muted-foreground">
                <tr>
                  <th scope="col" className="py-1.5 text-left font-medium">When</th>
                  <th scope="col" className="py-1.5 text-left font-medium">Who</th>
                  <th scope="col" className="py-1.5 text-left font-medium">Action</th>
                  <th scope="col" className="py-1.5 text-left font-medium">Details</th>
                  <th scope="col" className="py-1.5 text-left font-medium">IP</th>
                </tr>
              </thead>
              <tbody>
                {q.data.items.map((a) => (
                  <tr key={a.id} className="border-t border-border align-top">
                    <td className="py-2 pr-3 whitespace-nowrap">{dateTime(a.created_at)}</td>
                    <td className="py-2 pr-3">{a.user?.name ?? "System"}</td>
                    <td className="py-2 pr-3 font-mono text-xs">{a.action}</td>
                    <td className="max-w-md truncate py-2 pr-3 font-mono text-xs text-muted-foreground" title={JSON.stringify(a.details)}>
                      {JSON.stringify(a.details)}
                    </td>
                    <td className="py-2 font-mono text-xs text-muted-foreground">{a.ip ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex items-center justify-end gap-2">
            <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>
              Previous
            </Button>
            <span className="text-xs text-muted-foreground">
              Page {page} of {Math.max(1, Math.ceil(q.data.total / q.data.page_size))}
            </span>
            <Button variant="secondary" size="sm" disabled={page * q.data.page_size >= q.data.total} onClick={() => setPage(page + 1)}>
              Next
            </Button>
          </div>
        </>
      )}
    </Section>
  );
}

