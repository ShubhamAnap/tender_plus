"use client";

import type { AuditOut, DocumentTextOut, EligibilityOut, NoteOut, SimilarTender, TenderDetail } from "@tenderpulse/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BadgeCheck, CheckCircle2, CircleHelp, Download, ExternalLink, FileText, Inbox, Plus, RefreshCw, Sparkles, Trash2, Trophy, Upload, XCircle } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Field, Input, NativeSelect, Textarea } from "@/components/ui/input";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/overlays";
import { Avatar, Badge, Card, CardContent, CardHeader, CardTitle, Checkbox, Skeleton, Tooltip } from "@/components/ui/primitives";
import { EmptyState } from "@/components/ui/states";
import { api } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { dateOnly, dateTime, inr, inrShort, istDayKey, num, relative } from "@/lib/format";
import { errMsg, useLookups } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import { RankMedal } from "./chips";
import { Fact } from "./preview-drawer";

const invalidate = (qc: ReturnType<typeof useQueryClient>, id: string) => {
  qc.invalidateQueries({ queryKey: ["tender", id] });
  qc.invalidateQueries({ queryKey: ["tenders"] });
};

/* ---------------- Overview ---------------- */

export function OverviewTab({ t }: { t: TenderDetail }) {
  const now = new Date().toISOString();
  const dates = [
    { label: "Published", at: t.published_at },
    { label: "Pre-bid meeting", at: t.prebid_at },
    { label: "Bid submission starts", at: t.bid_start_at },
    { label: "Bid submission closes", at: t.bid_end_at },
    { label: "Technical bid opening", at: t.bid_open_at },
  ].filter((d) => d.at) as { label: string; at: string }[];
  dates.sort((a, b) => a.at.localeCompare(b.at));
  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <div className="flex flex-col gap-6 xl:col-span-2">
        <Card>
          <CardHeader>
            <CardTitle>Key facts</CardTitle>
          </CardHeader>
          <CardContent>
            <dl className="grid grid-cols-2 gap-x-6 gap-y-4 md:grid-cols-3">
              <Fact label="Tender value"><span className="num">{inr(t.tender_value)}</span></Fact>
              <Fact label="EMD"><span className="num">{inr(t.emd_amount)}</span></Fact>
              <Fact label="Document fee"><span className="num">{inr(t.doc_fee)}</span></Fact>
              <Fact label="MSME exempt from EMD">{t.emd_exempt_msme ? "Yes" : "No"}</Fact>
              <Fact label="Startup exempt">{t.startup_exempt ? "Yes" : "No"}</Fact>
              <Fact label="Surety bond accepted">{t.surety_bond_allowed ? "Yes" : "No"}</Fact>
              <Fact label="Category"><span className="capitalize">{t.category}</span></Fact>
              <Fact label="Portal tender ID"><span className="font-mono text-xs">{t.portal_tender_id}</span></Fact>
              <Fact label="Last verified">{t.last_verified_at ? relative(t.last_verified_at) : "—"}</Fact>
            </dl>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Description</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-sm leading-relaxed whitespace-pre-line">{t.description || "No description on the portal listing."}</p>
            {t.product_tags.length > 0 && (
              <ul className="mt-4 flex flex-wrap gap-1.5" aria-label="Product tags">
                {t.product_tags.map((p) => (
                  <li key={p}>
                    <Badge tone="primary">{p}</Badge>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>
      <div className="flex flex-col gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Key dates</CardTitle>
          </CardHeader>
          <CardContent>
            <ol className="relative ml-2 border-l border-border">
              {dates.map((d) => {
                const past = d.at < now;
                return (
                  <li key={d.label} className="mb-4 ml-4 last:mb-0">
                    <span className={cn("absolute -left-1.5 mt-1 size-3 rounded-full border-2 border-card", past ? "bg-muted-foreground" : "bg-primary")} aria-hidden />
                    <p className={cn("text-sm font-medium", past && "text-muted-foreground")}>{d.label}</p>
                    <p className="text-xs text-muted-foreground">{dateTime(d.at)}</p>
                  </li>
                );
              })}
            </ol>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Buyer & location</CardTitle>
          </CardHeader>
          <CardContent>
            <dl className="flex flex-col gap-3">
              <Fact label="Organisation">{t.buyer_full?.name ?? "—"}</Fact>
              {t.buyer_full?.ministry && <Fact label="Ministry">{t.buyer_full.ministry}</Fact>}
              {t.buyer_full?.department && <Fact label="Department">{t.buyer_full.department}</Fact>}
              <Fact label="Location">{[t.location, t.district, t.state].filter(Boolean).join(", ") || "—"}</Fact>
            </dl>
            {t.buyer && (
              <Button asChild variant="link" size="sm" className="mt-2 px-0">
                <Link href={`/tenders?buyer=${t.buyer.id}&tab=all`}>All tenders from this buyer</Link>
              </Button>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

/* ---------------- Eligibility ---------------- */

export function EligibilityTab({ t }: { t: TenderDetail }) {
  const qc = useQueryClient();
  const canEdit = useCanEdit();
  const x = t.extracted;
  const elig = useQuery({
    queryKey: ["tender", t.id, "eligibility"],
    queryFn: () => api.get<EligibilityOut>(`/tenders/${t.id}/eligibility`),
    enabled: !!x,
  });
  const [edit, setEdit] = useState(false);
  const [form, setForm] = useState({ turnover_req: "", experience_req: "", bid_validity_days: "", performance_security_pct: "", eligibility_summary: "" });
  useEffect(() => {
    if (x)
      setForm({
        turnover_req: x.turnover_req?.toString() ?? "",
        experience_req: x.experience_req ?? "",
        bid_validity_days: x.bid_validity_days?.toString() ?? "",
        performance_security_pct: x.performance_security_pct?.toString() ?? "",
        eligibility_summary: x.eligibility_summary ?? "",
      });
  }, [x]);

  const save = useMutation({
    mutationFn: (verify: boolean) =>
      api.patch(`/tenders/${t.id}/extracted`, {
        verify,
        ...(edit
          ? {
              turnover_req: form.turnover_req ? Number(form.turnover_req) : null,
              experience_req: form.experience_req || null,
              bid_validity_days: form.bid_validity_days ? Number(form.bid_validity_days) : null,
              performance_security_pct: form.performance_security_pct ? Number(form.performance_security_pct) : null,
              eligibility_summary: form.eligibility_summary || null,
            }
          : {}),
      }),
    onSuccess: (_r, verify) => {
      toast.success(verify ? "Marked as verified" : "Saved");
      setEdit(false);
      invalidate(qc, t.id);
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const extract = useMutation({
    mutationFn: () => api.post(`/tenders/${t.id}/extract`),
    onSuccess: () => {
      toast.success("Key terms read from the documents", { description: "Check them against the PDF, then press Verify." });
      invalidate(qc, t.id);
    },
    onError: (e) => toast.error("AI extraction failed", { description: errMsg(e), duration: 10000 }),
  });
  const hasText = t.documents.some((d) => d.text_status === "done");

  if (!x)
    return (
      <EmptyState
        icon={<Sparkles className="size-6" />}
        title="No eligibility data yet"
        description={
          hasText
            ? "AI reads the tender documents and fills EMD, turnover, experience, OEM, Make-in-India, warranty and payment terms — each with the page it came from."
            : "No document text yet. Upload the tender PDF in the Documents tab; once it is read, AI can fill EMD, turnover, experience and other terms with page references."
        }
        action={
          <Button variant="primary" onClick={() => extract.mutate()} loading={extract.isPending} disabled={!canEdit || !hasText}>
            <Sparkles /> Extract with AI
          </Button>
        }
      />
    );

  type Verdict = "meet" | "fail" | "unknown";
  const clauses = (x.clauses ?? {}) as {
    warranty?: string;
    payment_terms?: string;
    delivery_period?: string;
    doc_fee?: string;
    location?: string;
    unconfirmed?: string[];
    sources?: Record<string, { document: string; page: number }>;
  };
  const unconfirmed = new Set(clauses.unconfirmed ?? []);
  const kd = (x.key_dates ?? {}) as Record<string, string | undefined>;
  const isAi = (x.model ?? "").includes("openai:");
  const rows: { key?: string; label: string; value: React.ReactNode; page?: number; verdict?: Verdict }[] = [
    { key: "emd", label: "EMD", value: <span className="num">{inr(x.emd)}</span>, page: x.page_refs.emd as number },
    { key: "tender_value", label: "Tender value", value: <span className="num">{inr(x.tender_value)}</span>, page: x.page_refs.tender_value as number },
    {
      key: "turnover_req",
      label: "Average annual turnover required",
      value: <span className="num">{inr(x.turnover_req)}</span>,
      page: x.page_refs.turnover_req as number,
    },
    { key: "experience_req", label: "Past experience", value: x.experience_req ?? "—", page: x.page_refs.experience_req as number },
    { key: "oem_required", label: "OEM / authorisation required", value: x.oem_required === null ? "—" : x.oem_required ? "Yes" : "No", page: x.page_refs.oem_required as number },
    {
      key: "msme_exemption",
      label: "MSME exemption",
      value: x.msme_exemption === null ? "—" : x.msme_exemption ? "Available" : "Not available",
      page: x.page_refs.msme_exemption as number,
    },
    { key: "make_in_india_clause", label: "Make in India clause", value: x.make_in_india_clause === null ? "—" : x.make_in_india_clause ? "Yes" : "No", page: x.page_refs.make_in_india_clause as number },
    { key: "bid_validity_days", label: "Bid validity", value: x.bid_validity_days ? `${x.bid_validity_days} days` : "—", page: x.page_refs.bid_validity_days as number },
    { key: "performance_security_pct", label: "Performance security", value: x.performance_security_pct !== null ? `${x.performance_security_pct}%` : "—", page: x.page_refs.performance_security_pct as number },
    ...(
      [
        ["doc_fee", "Tender / document fee", clauses.doc_fee ? <span className="num">{inr(Number(clauses.doc_fee))}</span> : null],
        ["warranty", "Warranty", clauses.warranty],
        ["payment_terms", "Payment terms", clauses.payment_terms],
        ["delivery_period", "Delivery / completion period", clauses.delivery_period],
        ["location", "Place of delivery / work", clauses.location],
        ["bid_end_at", "Bid submission deadline (document)", kd.bid_end_at ? dateTime(kd.bid_end_at) : null],
        ["bid_open_at", "Bid opening (document)", kd.bid_open_at ? dateTime(kd.bid_open_at) : null],
        ["prebid_at", "Pre-bid meeting", kd.prebid_at ? dateTime(kd.prebid_at) : null],
      ] as [string, string, React.ReactNode][]
    )
      .filter(([, , v]) => v)
      .map(([key, label, value]) => ({ key, label, value, page: x.page_refs[key] as number | undefined })),
  ];
  const VERDICT = {
    meet: { icon: CheckCircle2, cls: "text-success-text", text: "You meet this" },
    fail: { icon: XCircle, cls: "text-danger-text", text: "You don't meet this" },
    unknown: { icon: CircleHelp, cls: "text-muted-foreground", text: "Fill the company profile in Settings to check" },
  };

  return (
    <div className="flex flex-col gap-4">
      {elig.data && <CanWeBid e={elig.data} />}
      <Card>
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3">
        <div>
          <CardTitle className="flex items-center gap-2">
            Eligibility & key clauses
            {x.verified_at ? (
              <Badge tone="success">
                <BadgeCheck className="size-3" /> Verified {relative(x.verified_at)}
              </Badge>
            ) : (
              <Badge tone="warning">Not verified</Badge>
            )}
          </CardTitle>
          <p className="mt-1 text-xs text-muted-foreground">
            {isAi
              ? `Read by AI (${(x.model ?? "").split("openai:")[1]})${(x.model ?? "").startsWith("gem-") ? " + GeM bid document" : ""} · confidence ${x.confidence !== null ? `${Math.round(x.confidence * 100)}%` : "—"} · always check against the PDF.`
              : x.model === "gem-bid-document"
                ? "Read from the GeM bid document · always check against the PDF."
                : `Source: ${x.model ?? "demo"} · confidence ${x.confidence !== null ? `${Math.round(x.confidence * 100)}%` : "—"} · always check against the PDF.`}
          </p>
          {unconfirmed.size > 0 && (
            <p className="mt-1 text-xs text-warning-text">Amounts marked “check” were not found on the page the AI cited — confirm them in the PDF.</p>
          )}
        </div>
        {canEdit && (
          <div className="flex flex-wrap gap-2">
            {!x.verified_at && !edit && hasText && (
              <Button variant="ghost" onClick={() => extract.mutate()} loading={extract.isPending}>
                <Sparkles /> {isAi ? "Read again with AI" : "Fill gaps with AI"}
              </Button>
            )}
            <Button variant="secondary" onClick={() => setEdit(!edit)}>
              {edit ? "Cancel" : "Edit"}
            </Button>
            {edit ? (
              <Button variant="primary" onClick={() => save.mutate(false)} loading={save.isPending}>
                Save
              </Button>
            ) : (
              <Button variant="primary" onClick={() => save.mutate(true)} loading={save.isPending} disabled={!!x.verified_at}>
                <BadgeCheck /> Verify
              </Button>
            )}
          </div>
        )}
      </CardHeader>
      <CardContent>
        {edit ? (
          <div className="grid gap-4 md:grid-cols-2">
            <Field label="Turnover required (₹)" htmlFor="tr">
              <Input id="tr" inputMode="numeric" value={form.turnover_req} onChange={(e) => setForm({ ...form, turnover_req: e.target.value })} />
            </Field>
            <Field label="Bid validity (days)" htmlFor="bv">
              <Input id="bv" inputMode="numeric" value={form.bid_validity_days} onChange={(e) => setForm({ ...form, bid_validity_days: e.target.value })} />
            </Field>
            <Field label="Performance security (%)" htmlFor="ps">
              <Input id="ps" inputMode="decimal" value={form.performance_security_pct} onChange={(e) => setForm({ ...form, performance_security_pct: e.target.value })} />
            </Field>
            <Field label="Past experience" htmlFor="ex" className="md:col-span-2">
              <Textarea id="ex" rows={2} value={form.experience_req} onChange={(e) => setForm({ ...form, experience_req: e.target.value })} />
            </Field>
            <Field label="Summary" htmlFor="sm" className="md:col-span-2">
              <Textarea id="sm" rows={3} value={form.eligibility_summary} onChange={(e) => setForm({ ...form, eligibility_summary: e.target.value })} />
            </Field>
          </div>
        ) : (
          <>
            {x.eligibility_summary && <p className="mb-4 rounded-[var(--radius-input)] bg-muted p-3 text-sm">{x.eligibility_summary}</p>}
            <table className="w-full text-sm">
              <caption className="sr-only">Extracted eligibility fields</caption>
              <tbody>
                {rows.map((r) => {
                  const v = r.verdict ? VERDICT[r.verdict] : null;
                  return (
                    <tr key={r.label} className="border-t border-border first:border-0">
                      <th scope="row" className="w-1/3 py-2.5 pr-4 text-left font-normal text-muted-foreground">
                        {r.label}
                      </th>
                      <td className="py-2.5 font-medium">
                        {r.value}
                        {r.key && unconfirmed.has(r.key) && (
                          <Badge tone="warning" className="ml-2">
                            check
                          </Badge>
                        )}
                      </td>
                      <td className="w-14 py-2.5 text-right text-xs text-muted-foreground">
                        {r.page ? (
                          r.key && clauses.sources?.[r.key] ? (
                            <Tooltip content={`${clauses.sources[r.key].document}, page ${r.page}`}>
                              <span tabIndex={0} className="cursor-help underline decoration-dotted underline-offset-2">
                                p. {r.page}
                              </span>
                            </Tooltip>
                          ) : (
                            `p. ${r.page}`
                          )
                        ) : (
                          ""
                        )}
                      </td>
                      <td className="w-8 py-2.5 text-right">
                        {v && (
                          <Tooltip content={v.text}>
                            <v.icon tabIndex={0} className={cn("ml-auto size-4", v.cls)} aria-label={v.text} />
                          </Tooltip>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </>
        )}
      </CardContent>
      </Card>
    </div>
  );
}

const OVERALL: Record<EligibilityOut["overall"], { label: string; tone: "success" | "danger" | "warning" | "neutral"; text: string }> = {
  eligible: { label: "You qualify", tone: "success", text: "Your company profile meets every pre-qualification criterion found." },
  not_eligible: { label: "You don't qualify", tone: "danger", text: "At least one criterion is not met by your company profile." },
  check: { label: "Check before bidding", tone: "warning", text: "Some criteria need your profile data or a manual check." },
  unknown: { label: "Not checked", tone: "neutral", text: "No criteria found yet." },
};
const STATUS = {
  meet: { icon: CheckCircle2, cls: "text-success-text", label: "Meets" },
  fail: { icon: XCircle, cls: "text-danger-text", label: "Does not meet" },
  unsure: { icon: CircleHelp, cls: "text-warning-text", label: "Check" },
} as const;

function CanWeBid({ e }: { e: EligibilityOut }) {
  if (e.overall === "unknown") return null;
  const o = OVERALL[e.overall];
  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
        <div>
          <CardTitle className="flex flex-wrap items-center gap-2">
            Can we bid?
            <Badge tone={o.tone}>{o.label}</Badge>
          </CardTitle>
          <p className="mt-1 text-xs text-muted-foreground">
            {o.text} {e.counts.meet ?? 0} met · {e.counts.fail ?? 0} not met · {e.counts.unsure ?? 0} to check.
            {e.source === "fields" ? " Criteria taken from the portal's fields; run AI extraction for the full list." : ""}
          </p>
        </div>
        <Button asChild variant="secondary" size="sm">
          <Link href="/settings?section=company">Company profile</Link>
        </Button>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {e.profile_gaps.length > 0 && (
          <p className="rounded-[var(--radius-input)] bg-warning-soft px-3 py-2 text-sm text-warning-text">
            Add to your company profile to check more: {e.profile_gaps.join(", ")}.
          </p>
        )}
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <caption className="sr-only">Pre-qualification criteria and whether your company meets them</caption>
            <thead className="text-xs text-muted-foreground">
              <tr>
                <th scope="col" className="py-1.5 pr-3 text-left font-medium">Criterion</th>
                <th scope="col" className="py-1.5 pr-3 text-left font-medium">Your profile</th>
                <th scope="col" className="w-40 py-1.5 pr-3 text-left font-medium">Result</th>
                <th scope="col" className="w-14 py-1.5 text-right font-medium">Page</th>
              </tr>
            </thead>
            <tbody>
              {e.criteria.map((c, i) => {
                const st = STATUS[c.status];
                return (
                  <tr key={i} className="border-t border-border align-top">
                    <td className="py-2.5 pr-3">{c.text}</td>
                    <td className="py-2.5 pr-3 text-muted-foreground">{c.yours ?? "—"}</td>
                    <td className="py-2.5 pr-3">
                      <span className={cn("flex items-center gap-1.5 font-medium", st.cls)}>
                        <st.icon className="size-4 shrink-0" aria-hidden /> {st.label}
                      </span>
                      {c.reason && <span className="mt-0.5 block text-xs text-muted-foreground">{c.reason}</span>}
                    </td>
                    <td className="py-2.5 text-right text-xs text-muted-foreground">
                      {c.page ? (
                        c.document ? (
                          <Tooltip content={`${c.document}, page ${c.page}`}>
                            <span tabIndex={0} className="cursor-help underline decoration-dotted underline-offset-2">
                              p. {c.page}
                            </span>
                          </Tooltip>
                        ) : (
                          `p. ${c.page}`
                        )
                      ) : (
                        ""
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </CardContent>
    </Card>
  );
}

/* ---------------- Documents ---------------- */

type Doc = TenderDetail["documents"][number];

const TEXT_STATUS: Record<string, { label: string; tone: "success" | "warning" | "danger" | "neutral" | "info" }> = {
  done: { label: "Text read", tone: "success" },
  pending: { label: "Reading…", tone: "info" },
  needs_ocr: { label: "Scanned – needs OCR", tone: "warning" },
  failed: { label: "Could not read", tone: "danger" },
  no_file: { label: "On portal only", tone: "neutral" },
};

function DocStatus({ d }: { d: Doc }) {
  const s = TEXT_STATUS[d.text_status] ?? TEXT_STATUS.pending;
  const badge = (
    <Badge tone={s.tone}>
      {s.label}
      {d.text_status === "done" && d.ocr_pages ? ` · ${d.ocr_pages} by OCR` : ""}
    </Badge>
  );
  return d.text_error ? <Tooltip content={d.text_error}>{badge}</Tooltip> : badge;
}

function UploadDocument({ tenderId }: { tenderId: string }) {
  const qc = useQueryClient();
  const [kind, setKind] = useState("nit");
  const upload = useMutation({
    mutationFn: async (file: File) => {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("kind", kind);
      return api.post(`/tenders/${tenderId}/documents`, fd);
    },
    onSuccess: () => {
      toast.success("Document uploaded", { description: "Its text is being read; scanned pages take a little longer." });
      qc.invalidateQueries({ queryKey: ["tender", tenderId] });
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  return (
    <div className="flex flex-wrap items-center gap-2">
      <NativeSelect aria-label="Document type" className="h-8 w-auto text-xs" value={kind} onChange={(e) => setKind(e.target.value)}>
        <option value="nit">NIT / tender document</option>
        <option value="boq">BOQ</option>
        <option value="corrigendum">Corrigendum</option>
        <option value="bid_doc">Bid document</option>
        <option value="other">Other</option>
      </NativeSelect>
      <Button asChild variant="secondary" size="sm" disabled={upload.isPending}>
        <label className="cursor-pointer">
          <Upload /> {upload.isPending ? "Uploading…" : "Upload PDF"}
          <input
            type="file"
            accept="application/pdf,.pdf"
            className="sr-only"
            onChange={(e) => {
              const f = e.target.files?.[0];
              e.target.value = "";
              if (!f) return;
              if (f.size > 25 * 1024 * 1024) return toast.error("The file is larger than 25 MB");
              upload.mutate(f);
            }}
          />
        </label>
      </Button>
    </div>
  );
}

function DocumentText({ id }: { id: string }) {
  const q = useQuery({ queryKey: ["doc-text", id], queryFn: () => api.get<DocumentTextOut>(`/documents/${id}/text`) });
  if (q.isLoading) return <Skeleton className="h-[70vh] rounded-none" />;
  if (!q.data?.pages.length)
    return <EmptyState title="No text yet" description={q.data?.text_error ?? "The text of this document has not been read yet."} />;
  return (
    <div className="h-[70vh] overflow-y-auto px-4 py-3">
      {q.data.pages.map((p) => (
        <section key={p.page_no} className="mb-5" aria-label={`Page ${p.page_no}`}>
          <p className="mb-1 flex items-center gap-2 text-xs font-medium text-muted-foreground">
            Page {p.page_no}
            {p.ocr && <Badge tone="info">OCR</Badge>}
          </p>
          <pre className="font-sans text-sm whitespace-pre-wrap">{p.text || "—"}</pre>
        </section>
      ))}
    </div>
  );
}

export function DocumentsTab({ t }: { t: TenderDetail }) {
  const qc = useQueryClient();
  const canEdit = useCanEdit();
  const [active, setActive] = useState(t.documents[0]?.id ?? null);
  const [view, setView] = useState<"pdf" | "text">("pdf");
  const [url, setUrl] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const doc = t.documents.find((d) => d.id === active);
  const reading = t.documents.some((d) => d.text_status === "pending" && d.has_file);

  useEffect(() => {
    if (!reading) return;
    const timer = setInterval(() => qc.invalidateQueries({ queryKey: ["tender", t.id] }), 5000);
    return () => clearInterval(timer);
  }, [reading, qc, t.id]);

  useEffect(() => {
    setUrl(null);
    if (!doc?.has_file) return;
    let revoke: string | null = null;
    setLoading(true);
    api
      .blob(`/documents/${doc.id}/file`)
      .then(({ blob }) => {
        revoke = URL.createObjectURL(blob);
        setUrl(revoke);
      })
      .catch((e) => toast.error(errMsg(e)))
      .finally(() => setLoading(false));
    return () => {
      if (revoke) URL.revokeObjectURL(revoke);
    };
  }, [doc?.id, doc?.has_file]);

  const reread = useMutation({
    mutationFn: (id: string) => api.post(`/documents/${id}/reread`),
    onSuccess: () => {
      toast.success("Reading the document again");
      qc.invalidateQueries({ queryKey: ["tender", t.id] });
      qc.invalidateQueries({ queryKey: ["doc-text"] });
    },
    onError: (e) => toast.error(errMsg(e)),
  });

  if (!t.documents.length)
    return (
      <EmptyState
        title="No documents"
        description="The portal listing has no attached documents yet. Downloaded the tender PDF yourself? Upload it here and its text will be read."
        action={canEdit ? <UploadDocument tenderId={t.id} /> : undefined}
      />
    );
  return (
    <div className="grid gap-4 lg:grid-cols-[18rem_1fr]">
      <div className="flex flex-col gap-3">
        <ul className="flex flex-col gap-1" aria-label="Documents">
          {t.documents.map((d) => (
            <li key={d.id}>
              <button
                type="button"
                onClick={() => setActive(d.id)}
                aria-current={d.id === active}
                className={cn("flex w-full items-start gap-2 rounded-[var(--radius-input)] px-3 py-2 text-left text-sm hover:bg-muted", d.id === active && "bg-primary-soft text-primary-text")}
              >
                <FileText className="mt-0.5 size-4 shrink-0" aria-hidden />
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-medium">{d.name}</span>
                  <span className="text-xs text-muted-foreground">
                    <span className="capitalize">{d.kind.replace("_", " ")}</span>
                    {d.pages ? ` · ${d.pages} pages` : ""}
                    {d.size_bytes ? ` · ${(d.size_bytes / 1024).toFixed(0)} KB` : ""}
                  </span>
                  <span className="mt-1 block">
                    <DocStatus d={d} />
                  </span>
                </span>
              </button>
            </li>
          ))}
        </ul>
        {canEdit && <UploadDocument tenderId={t.id} />}
      </div>
      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-2">
          <p className="min-w-0 truncate text-sm font-medium">{doc?.name}</p>
          <div className="flex items-center gap-1">
            {doc?.has_file && (
              <div role="group" aria-label="View" className="flex rounded-[var(--radius-input)] border border-border p-0.5">
                {(["pdf", "text"] as const).map((v) => (
                  <Button key={v} size="sm" variant={view === v ? "subtle" : "ghost"} className="h-7" aria-pressed={view === v} onClick={() => setView(v)}>
                    {v === "pdf" ? "PDF" : "Text"}
                  </Button>
                ))}
              </div>
            )}
            {canEdit && doc?.has_file && ["failed", "needs_ocr"].includes(doc.text_status) && (
              <Button variant="ghost" size="sm" disabled={reread.isPending} onClick={() => reread.mutate(doc.id)}>
                <RefreshCw /> Read again
              </Button>
            )}
            {url && (
              <Button asChild variant="ghost" size="sm">
                <a href={url} download={doc?.name}>
                  <Download /> Download
                </a>
              </Button>
            )}
          </div>
        </div>
        {!doc?.has_file ? (
          <EmptyState
            title="This document is on the portal"
            description="The portal needs a CAPTCHA or its own login to download it, so we link to it instead. Download it there and upload the PDF here to have its text read."
            action={
              doc?.url ? (
                <Button asChild variant="secondary" size="sm">
                  <a href={doc.url} target="_blank" rel="noreferrer">
                    <ExternalLink /> Open on the portal
                  </a>
                </Button>
              ) : undefined
            }
          />
        ) : view === "text" ? (
          <DocumentText id={doc.id} key={`${doc.id}-${doc.text_status}`} />
        ) : loading || !url ? (
          <Skeleton className="h-[70vh] rounded-none" />
        ) : (
          <iframe src={url} title={doc?.name ?? "Document"} className="h-[70vh] w-full bg-white" />
        )}
      </Card>
    </div>
  );
}

/* ---------------- Corrigenda ---------------- */

export function CorrigendaTab({ t }: { t: TenderDetail }) {
  if (!t.corrigenda.length) return <EmptyState title="No corrigenda" description="Changes to dates, EMD or BOQ published by the buyer will appear here with old → new values." />;
  return (
    <ol className="relative ml-3 border-l border-border">
      {t.corrigenda.map((c) => (
        <li key={c.id} className="mb-6 ml-6">
          <span className="absolute -left-2 mt-1 size-4 rounded-full border-2 border-card bg-warning" aria-hidden />
          <p className="text-sm font-semibold">{c.title}</p>
          <p className="text-xs text-muted-foreground">{dateTime(c.published_at)}</p>
          <table className="mt-2 w-full max-w-2xl text-sm">
            <caption className="sr-only">Changes in {c.title}</caption>
            <thead className="text-xs text-muted-foreground">
              <tr>
                <th scope="col" className="py-1 text-left font-medium">Field</th>
                <th scope="col" className="py-1 text-left font-medium">Before</th>
                <th scope="col" className="py-1 text-left font-medium">After</th>
              </tr>
            </thead>
            <tbody>
              {c.changes.map((ch, i) => (
                <tr key={i} className="border-t border-border">
                  <td className="py-1.5 pr-3 font-medium">{String(ch.field)}</td>
                  <td className="py-1.5 pr-3">
                    <del className="rounded bg-danger-soft px-1 text-danger-text">{String(ch.old ?? "—")}</del>
                  </td>
                  <td className="py-1.5">
                    <ins className="rounded bg-success-soft px-1 text-success-text no-underline">{String(ch.new ?? "—")}</ins>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </li>
      ))}
    </ol>
  );
}

/* ---------------- BOQ ---------------- */

export function BoqTab({ t }: { t: TenderDetail }) {
  const items = t.extracted?.boq_items ?? [];
  if (!items.length) return <EmptyState title="No BOQ items" description="BOQ lines appear after AI extraction or manual entry." />;
  return (
    <Card className="overflow-x-auto">
      <table className="w-full text-sm">
        <caption className="sr-only">Bill of quantities</caption>
        <thead className="bg-muted text-xs text-muted-foreground">
          <tr>
            <th scope="col" className="w-12 px-4 py-2 text-left font-medium">#</th>
            <th scope="col" className="px-4 py-2 text-left font-medium">Item</th>
            <th scope="col" className="px-4 py-2 text-right font-medium">Qty</th>
            <th scope="col" className="px-4 py-2 text-left font-medium">Unit</th>
            <th scope="col" className="px-4 py-2 text-left font-medium">Specification</th>
          </tr>
        </thead>
        <tbody>
          {items.map((b, i) => (
            <tr key={i} className="border-t border-border">
              <td className="num px-4 py-2 text-muted-foreground">{i + 1}</td>
              <td className="px-4 py-2 font-medium">{String(b.item ?? "—")}</td>
              <td className="num px-4 py-2 text-right">{num(Number(b.qty ?? 0))}</td>
              <td className="px-4 py-2">{String(b.unit ?? "—")}</td>
              <td className="px-4 py-2 text-muted-foreground">{String(b.spec ?? "—")}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

/* ---------------- Results ---------------- */

type ManualRow = { bidder_name: string; rank: string; quoted_price: string; technical_status: "qualified" | "disqualified" | "unknown"; is_winner: boolean };

function AddResultDialog({ t, open, onOpenChange }: { t: TenderDetail; open: boolean; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient();
  const blank = (rank: number): ManualRow => ({ bidder_name: "", rank: String(rank), quoted_price: "", technical_status: "qualified", is_winner: rank === 1 });
  const [rows, setRows] = useState<ManualRow[]>([blank(1), blank(2), blank(3)]);
  const [awarded, setAwarded] = useState("");
  const [date, setDate] = useState(istDayKey(new Date()));
  const m = useMutation({
    mutationFn: () =>
      api.post("/results", {
        tender_id: t.id,
        rows: rows
          .filter((r) => r.bidder_name.trim())
          .map((r) => ({ bidder_name: r.bidder_name.trim(), rank: r.rank ? Number(r.rank) : null, quoted_price: r.quoted_price ? Number(r.quoted_price) : null, technical_status: r.technical_status, is_winner: r.is_winner })),
        awarded_value: awarded ? Number(awarded) : null,
        award_date: date || null,
        replace_existing: true,
      }),
    onSuccess: () => {
      toast.success("Result saved");
      invalidate(qc, t.id);
      qc.invalidateQueries({ queryKey: ["results"] });
      onOpenChange(false);
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const upd = (i: number, p: Partial<ManualRow>) => setRows(rows.map((r, j) => (j === i ? { ...r, ...p } : r)));
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="Add result manually" description="Bidder names are matched to existing competitors (fuzzy). Replaces existing rows for this tender." className="sm:max-w-3xl">
        <div className="flex flex-col gap-2">
          <div className="grid grid-cols-[1fr_4rem_8rem_8rem_4rem_2rem] gap-2 text-xs font-medium text-muted-foreground">
            <span>Bidder</span>
            <span>Rank</span>
            <span>Quoted ₹</span>
            <span>Technical</span>
            <span>Winner</span>
            <span />
          </div>
          {rows.map((r, i) => (
            <div key={i} className="grid grid-cols-[1fr_4rem_8rem_8rem_4rem_2rem] items-center gap-2">
              <Input aria-label={`Bidder ${i + 1}`} value={r.bidder_name} onChange={(e) => upd(i, { bidder_name: e.target.value })} placeholder="Company name" />
              <Input aria-label={`Rank ${i + 1}`} inputMode="numeric" value={r.rank} onChange={(e) => upd(i, { rank: e.target.value })} />
              <Input aria-label={`Price ${i + 1}`} inputMode="numeric" value={r.quoted_price} onChange={(e) => upd(i, { quoted_price: e.target.value })} />
              <NativeSelect aria-label={`Technical status ${i + 1}`} value={r.technical_status} onChange={(e) => upd(i, { technical_status: e.target.value as ManualRow["technical_status"] })}>
                <option value="qualified">Qualified</option>
                <option value="disqualified">Disqualified</option>
                <option value="unknown">Unknown</option>
              </NativeSelect>
              <Checkbox aria-label={`Winner ${i + 1}`} checked={r.is_winner} onCheckedChange={(c) => setRows(rows.map((x, j) => ({ ...x, is_winner: j === i ? c === true : c === true ? false : x.is_winner })))} />
              <Button variant="ghost" size="icon-sm" aria-label={`Remove row ${i + 1}`} onClick={() => setRows(rows.filter((_, j) => j !== i))}>
                <Trash2 />
              </Button>
            </div>
          ))}
          <Button variant="link" size="sm" className="self-start" onClick={() => setRows([...rows, blank(rows.length + 1)])}>
            <Plus /> Add bidder
          </Button>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Awarded value (₹)" htmlFor="aw">
              <Input id="aw" inputMode="numeric" value={awarded} onChange={(e) => setAwarded(e.target.value)} />
            </Field>
            <Field label="Award date" htmlFor="ad">
              <Input id="ad" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
            </Field>
          </div>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button variant="primary" onClick={() => m.mutate()} loading={m.isPending} disabled={!rows.some((r) => r.bidder_name.trim())}>
            Save result
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function ResultsTab({ t }: { t: TenderDetail }) {
  const qc = useQueryClient();
  const canEdit = useCanEdit();
  const [open, setOpen] = useState(false);
  const queue = useMutation({
    mutationFn: () => api.post(`/tenders/${t.id}/results-queue`),
    onSuccess: () => {
      toast.success("Sent to the Results Queue");
      invalidate(qc, t.id);
      qc.invalidateQueries({ queryKey: ["lookups"] });
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  const actions = canEdit && (
    <div className="flex gap-2">
      {t.queue_item_id ? (
        <Button asChild variant="secondary">
          <Link href="/results-queue">
            <Inbox /> In Results Queue
          </Link>
        </Button>
      ) : (
        <Button variant="secondary" onClick={() => queue.mutate()} loading={queue.isPending}>
          <Inbox /> Send to results queue
        </Button>
      )}
      <Button variant="primary" onClick={() => setOpen(true)}>
        <Plus /> Add result manually
      </Button>
    </div>
  );
  return (
    <>
      {!t.results.length ? (
        <EmptyState icon={<Trophy className="size-6" />} title="No results yet" description="Results are fetched from the portal after technical/financial opening. CAPTCHA-gated pages go to the Results Queue." action={actions} />
      ) : (
        <Card>
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3">
            <div>
              <CardTitle>Bid results</CardTitle>
              <p className="mt-1 text-xs text-muted-foreground">
                {t.results[0].award_date ? `Awarded ${dateOnly(t.results[0].award_date)}` : "Award date unknown"} · source: {t.results[0].source}
                {t.results[0].awarded_value ? ` · awarded value ${inrShort(t.results[0].awarded_value)}` : ""}
              </p>
            </div>
            {actions}
          </CardHeader>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <caption className="sr-only">Bid results ranked</caption>
              <thead className="bg-muted text-xs text-muted-foreground">
                <tr>
                  <th scope="col" className="px-4 py-2 text-left font-medium">Rank</th>
                  <th scope="col" className="px-4 py-2 text-left font-medium">Bidder</th>
                  <th scope="col" className="px-4 py-2 text-right font-medium">Quoted price</th>
                  <th scope="col" className="px-4 py-2 text-right font-medium">% above L1</th>
                  <th scope="col" className="px-4 py-2 text-left font-medium">Technical</th>
                </tr>
              </thead>
              <tbody>
                {t.results.map((r) => (
                  <tr key={r.id} className={cn("border-t border-border", r.bidder.is_us && "bg-primary-soft/50")}>
                    <td className="px-4 py-2.5">
                      <RankMedal rank={r.rank} />
                    </td>
                    <td className="px-4 py-2.5">
                      <Link href={`/competitors/${r.bidder.id}`} className="font-medium hover:text-primary-text hover:underline">
                        {r.bidder.name}
                      </Link>
                      {r.bidder.is_us && <Badge tone="primary" className="ml-2">Us</Badge>}
                      {r.is_winner && (
                        <Badge tone="success" className="ml-2">
                          <Trophy className="size-3" /> Winner
                        </Badge>
                      )}
                    </td>
                    <td className="num px-4 py-2.5 text-right">{inr(r.quoted_price)}</td>
                    <td className="num px-4 py-2.5 text-right">{r.pct_above_l1 == null ? "—" : r.pct_above_l1 === 0 ? "L1" : `+${r.pct_above_l1.toFixed(1)}%`}</td>
                    <td className="px-4 py-2.5">
                      <Badge tone={r.technical_status === "qualified" ? "success" : r.technical_status === "disqualified" ? "danger" : "neutral"} className="capitalize">
                        {r.technical_status}
                      </Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
      <AddResultDialog t={t} open={open} onOpenChange={setOpen} />
    </>
  );
}

/* ---------------- Similar & history ---------------- */

export function SimilarTab({ t }: { t: TenderDetail }) {
  const q = useQuery({ queryKey: ["tender", t.id, "similar"], queryFn: () => api.get<SimilarTender[]>(`/tenders/${t.id}/similar`) });
  if (!q.data) return <Skeleton className="h-64" />;
  if (!q.data.length) return <EmptyState title="No similar tenders" description="Past tenders from the same buyer or for the same item appear here with winners and prices." />;
  return (
    <Card className="overflow-x-auto">
      <table className="w-full text-sm">
        <caption className="sr-only">Similar and past tenders</caption>
        <thead className="bg-muted text-xs text-muted-foreground">
          <tr>
            <th scope="col" className="px-4 py-2 text-left font-medium">Tender</th>
            <th scope="col" className="px-4 py-2 text-left font-medium">Why</th>
            <th scope="col" className="px-4 py-2 text-left font-medium">Published</th>
            <th scope="col" className="px-4 py-2 text-right font-medium">Value</th>
            <th scope="col" className="px-4 py-2 text-left font-medium">Winner</th>
            <th scope="col" className="px-4 py-2 text-right font-medium">Winning price</th>
          </tr>
        </thead>
        <tbody>
          {q.data.map((s) => (
            <tr key={s.id} className="border-t border-border">
              <td className="max-w-md px-4 py-2.5">
                <Link href={`/tenders/${s.id}`} className="line-clamp-2 font-medium hover:text-primary-text hover:underline">
                  {s.title}
                </Link>
                <p className="truncate text-xs text-muted-foreground">{s.buyer}</p>
              </td>
              <td className="px-4 py-2.5">
                <Badge tone="outline">{s.reason}</Badge>
              </td>
              <td className="px-4 py-2.5 whitespace-nowrap">{dateOnly(s.published_at)}</td>
              <td className="num px-4 py-2.5 text-right">{inrShort(s.tender_value)}</td>
              <td className="px-4 py-2.5">{s.winner ?? <span className="text-muted-foreground">{s.status}</span>}</td>
              <td className="num px-4 py-2.5 text-right">{inrShort(s.winning_price)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

/* ---------------- Activity ---------------- */

function NoteBody({ body }: { body: string }) {
  return (
    <p className="text-sm whitespace-pre-line">
      {body.split(/(@[\w.-]+)/g).map((p, i) =>
        p.startsWith("@") ? (
          <span key={i} className="rounded bg-primary-soft px-0.5 font-medium text-primary-text">
            {p}
          </span>
        ) : (
          p
        ),
      )}
    </p>
  );
}

export function ActivityTab({ t }: { t: TenderDetail }) {
  const qc = useQueryClient();
  const canEdit = useCanEdit();
  const lookups = useLookups();
  const notes = useQuery({ queryKey: ["tender", t.id, "notes"], queryFn: () => api.get<NoteOut[]>(`/tenders/${t.id}/notes`) });
  const audit = useQuery({ queryKey: ["tender", t.id, "activity"], queryFn: () => api.get<AuditOut[]>(`/tenders/${t.id}/activity`) });
  const [body, setBody] = useState("");
  const mention = body.match(/@([\w.-]*)$/)?.[1];
  const suggestions = useMemo(
    () => (mention === undefined ? [] : (lookups.data?.users ?? []).filter((u) => u.email.split("@")[0].toLowerCase().startsWith(mention.toLowerCase())).slice(0, 5)),
    [mention, lookups.data],
  );
  const add = useMutation({
    mutationFn: () => api.post(`/tenders/${t.id}/notes`, { body }),
    onSuccess: () => {
      setBody("");
      qc.invalidateQueries({ queryKey: ["tender", t.id, "notes"] });
      qc.invalidateQueries({ queryKey: ["tender", t.id, "activity"] });
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  return (
    <div className="grid gap-6 xl:grid-cols-2">
      <Card>
        <CardHeader>
          <CardTitle>Notes & comments</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          {canEdit && (
            <form
              className="relative flex flex-col gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (body.trim()) add.mutate();
              }}
            >
              <Textarea rows={3} value={body} onChange={(e) => setBody(e.target.value)} placeholder="Add a note — type @ to mention a teammate" aria-label="New note" />
              {suggestions.length > 0 && (
                <ul className="absolute top-full z-10 mt-1 w-64 rounded-[var(--radius-input)] border border-border bg-card shadow-lg" role="listbox" aria-label="Mention suggestions">
                  {suggestions.map((u) => (
                    <li key={u.id}>
                      <button
                        type="button"
                        className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm hover:bg-muted"
                        onClick={() => setBody(body.replace(/@[\w.-]*$/, `@${u.email.split("@")[0]} `))}
                      >
                        <Avatar name={u.name} className="size-5 text-[10px]" /> {u.name}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              <Button type="submit" variant="primary" size="sm" className="self-end" loading={add.isPending} disabled={!body.trim()}>
                Add note
              </Button>
            </form>
          )}
          {!notes.data ? (
            <Skeleton className="h-24" />
          ) : notes.data.length === 0 ? (
            <p className="text-sm text-muted-foreground">No notes yet.</p>
          ) : (
            <ul className="flex flex-col gap-4">
              {notes.data.map((n) => (
                <li key={n.id} className="flex gap-3">
                  <Avatar name={n.user?.name} className="size-8" />
                  <div className="min-w-0 flex-1">
                    <p className="text-xs">
                      <span className="font-semibold">{n.user?.name ?? "Someone"}</span> <span className="text-muted-foreground">· {relative(n.created_at)}</span>
                    </p>
                    <NoteBody body={n.body} />
                  </div>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Audit trail</CardTitle>
        </CardHeader>
        <CardContent>
          {!audit.data ? (
            <Skeleton className="h-24" />
          ) : audit.data.length === 0 ? (
            <p className="text-sm text-muted-foreground">No activity yet.</p>
          ) : (
            <ol className="flex flex-col gap-3">
              {audit.data.map((a) => (
                <li key={a.id} className="flex items-start gap-3 text-sm">
                  <span className="mt-1.5 size-2 shrink-0 rounded-full bg-muted-foreground" aria-hidden />
                  <div>
                    <p>
                      <span className="font-medium">{a.user?.name ?? "System"}</span> <span className="text-muted-foreground">{a.action.replace(/[._]/g, " ")}</span>
                    </p>
                    <p className="text-xs text-muted-foreground">{dateTime(a.created_at)}</p>
                  </div>
                </li>
              ))}
            </ol>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
