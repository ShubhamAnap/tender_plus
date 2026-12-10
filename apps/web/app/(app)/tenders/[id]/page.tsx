"use client";

import type { TrackingOut } from "@tenderpulse/api-client";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ChevronDown, Copy, Download, ExternalLink, FileArchive, FileSpreadsheet, Files, Mail, UserPlus } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { toast } from "sonner";
import { AssignDialog, FavouriteButton, ShareDialog, TrackButton } from "@/components/tenders/actions";
import { DemoBadge, PortalChip, RelevanceBadge, StageBadge, StatusBadge } from "@/components/tenders/chips";
import { ActivityTab, BoqTab, CorrigendaTab, DocumentsTab, EligibilityTab, OverviewTab, ResultsTab, SimilarTab } from "@/components/tenders/detail-tabs";
import { useTender } from "@/components/tenders/preview-drawer";
import { Button } from "@/components/ui/button";
import { Menu, MenuContent, MenuItem, MenuLabel, MenuTrigger } from "@/components/ui/overlays";
import { Badge, Card, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/primitives";
import { ErrorState } from "@/components/ui/states";
import { api, download } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { dateTime, daysLeft, inr, STAGE_LABELS, TENDER_TYPE_LABELS } from "@/lib/format";
import { errMsg, useHotkeys } from "@/lib/hooks";
import { cn } from "@/lib/utils";

function Countdown({ iso, status }: { iso: string | null; status: string }) {
  if (!iso) return null;
  const d = daysLeft(iso)!;
  const ms = new Date(iso).getTime() - Date.now();
  const closed = ms <= 0 || status !== "open";
  const hours = Math.floor((ms % 86_400_000) / 3_600_000);
  const tone = closed ? "bg-muted text-muted-foreground" : d < 3 ? "bg-danger-soft text-danger-text" : d <= 7 ? "bg-warning-soft text-warning-text" : "bg-primary-soft text-primary-text";
  return (
    <div className={cn("rounded-[var(--radius-card)] px-4 py-3 text-center", tone)} aria-label={`Bid closes ${dateTime(iso)}`}>
      <p className="num text-2xl leading-none font-semibold">{closed ? "Closed" : ms < 86_400_000 ? `${Math.max(0, Math.floor(ms / 3_600_000))}h` : `${Math.floor(ms / 86_400_000)}d ${hours}h`}</p>
      <p className="mt-1 text-xs">{closed ? dateTime(iso) : `left · ${dateTime(iso)}`}</p>
    </div>
  );
}

const STAGES = Object.keys(STAGE_LABELS);

function TenderDetail() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const canEdit = useCanEdit();
  const q = useTender(id);
  const [tab, setTab] = useState(useSearchParams().get("tab") ?? "overview");
  const [shareOpen, setShareOpen] = useState(false);
  const [assignOpen, setAssignOpen] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);

  const stage = useMutation({
    mutationFn: async (s: string) => {
      const t = q.data!;
      if (t.tracking_id) return api.patch<TrackingOut>(`/tracking/${t.tracking_id}`, { stage: s });
      return api.post<TrackingOut>(`/tenders/${t.id}/track`, { stage: s });
    },
    onSuccess: (r) => {
      toast.success(`Stage: ${STAGE_LABELS[r.stage]}`);
      qc.invalidateQueries({ queryKey: ["tender", id] });
      qc.invalidateQueries({ queryKey: ["tracking"] });
      qc.invalidateQueries({ queryKey: ["tenders"] });
    },
    onError: (e) => toast.error(errMsg(e)),
  });

  async function dl(kind: "zip" | "xlsx" | "pdf") {
    setBusy(kind);
    try {
      const path = kind === "zip" ? `/tenders/${id}/documents.zip` : `/tenders/${id}/export.${kind}`;
      const name = await download(path);
      toast.success("Downloaded", { description: name });
    } catch (e) {
      toast.error(errMsg(e));
    } finally {
      setBusy(null);
    }
  }

  useHotkeys({ e: () => void dl("xlsx"), Escape: () => router.back() });

  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const t = q.data;
  if (!t)
    return (
      <div className="flex flex-col gap-4">
        <Skeleton className="h-8 w-2/3" />
        <Skeleton className="h-32" />
        <Skeleton className="h-96" />
      </div>
    );

  const tabs = [
    { v: "overview", l: "Overview" },
    { v: "eligibility", l: "Eligibility" },
    { v: "documents", l: `Documents (${t.documents.length})` },
    { v: "corrigenda", l: `Corrigenda (${t.corrigenda.length})` },
    { v: "boq", l: "BOQ" },
    { v: "results", l: `Results${t.results.length ? ` (${t.results.length})` : ""}` },
    { v: "similar", l: "Similar & history" },
    { v: "activity", l: "Activity" },
  ];

  return (
    <div className="flex flex-col gap-5">
      <Button variant="link" size="sm" className="self-start px-0" onClick={() => router.back()}>
        <ArrowLeft /> Back
      </Button>

      <header className="flex flex-col gap-4 lg:flex-row lg:items-start">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <RelevanceBadge score={t.relevance_score} aiRelevant={t.ai_relevant} aiReason={t.ai_reason} />
            <StatusBadge status={t.status} />
            <PortalChip name={t.portal.name} family={t.portal.family} />
            <Badge tone="outline">{TENDER_TYPE_LABELS[t.tender_type] ?? t.tender_type}</Badge>
            {t.tracked_stage && <StageBadge stage={t.tracked_stage} />}
            <DemoBadge show={t.is_demo} />
            {t.ai_relevant === false && <Badge tone="neutral">Not relevant · left out of alerts</Badge>}
            {canEdit && <RelevanceMenu id={t.id} value={t.ai_relevant ?? null} byUser={!!t.ai_reason?.startsWith("Marked by")} />}
          </div>
          <h1 className="mt-2 text-xl leading-snug font-semibold tracking-tight md:text-2xl">{t.title}</h1>
          <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted-foreground">
            <span className="font-medium text-foreground">{t.buyer?.name ?? "—"}</span>
            {t.ref_no && (
              <button
                type="button"
                className="inline-flex items-center gap-1 rounded px-1 font-mono text-xs hover:bg-muted"
                onClick={() => navigator.clipboard.writeText(t.ref_no!).then(() => toast.success("Ref no copied"))}
                aria-label={`Copy reference number ${t.ref_no}`}
              >
                {t.ref_no} <Copy className="size-3" aria-hidden />
              </button>
            )}
            <span>{[t.district, t.state].filter(Boolean).join(", ")}</span>
          </div>
          {t.ra_number && (
            <p className="mt-2 text-sm">
              <Badge tone="info" className="mr-2 align-middle">Reverse auction</Badge>
              {t.ra_url ? (
                <a href={t.ra_url} target="_blank" rel="noreferrer" className="font-mono text-xs underline underline-offset-2">
                  {t.ra_number}
                </a>
              ) : (
                <span className="font-mono text-xs">{t.ra_number}</span>
              )}
              {t.ra_end_at && <span className="text-muted-foreground"> · ends {dateTime(t.ra_end_at)}</span>}
            </p>
          )}
          <dl className="mt-4 flex flex-wrap gap-x-8 gap-y-2">
            <div>
              <dt className="text-xs text-muted-foreground">Tender value</dt>
              <dd className="num text-lg font-semibold">{inr(t.tender_value)}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">EMD</dt>
              <dd className="num text-lg font-semibold">
                {inr(t.emd_amount)}
                {t.emd_exempt_msme && <Badge tone="success" className="ml-2 align-middle font-sans">MSME exempt</Badge>}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">Published</dt>
              <dd className="text-sm font-medium">{dateTime(t.published_at)}</dd>
            </div>
          </dl>
        </div>
        <Card className="flex shrink-0 flex-col gap-3 p-3 lg:w-80">
          <Countdown iso={t.bid_end_at} status={t.status} />
          <Button asChild variant="primary" className="w-full">
            <a href={t.source_url} target="_blank" rel="noreferrer">
              Open on official portal <ExternalLink />
            </a>
          </Button>
          <div className="flex gap-2">
            <div className="flex-1 [&>button]:w-full">
              <TrackButton t={t} size="md" withLabel />
            </div>
            {canEdit && t.tracked_stage && (
              <Menu>
                <MenuTrigger asChild>
                  <Button variant="secondary" loading={stage.isPending} className="flex-1">
                    {STAGE_LABELS[t.tracked_stage] ?? "Stage"} <ChevronDown />
                  </Button>
                </MenuTrigger>
                <MenuContent align="end">
                  <MenuLabel>Move to stage</MenuLabel>
                  {STAGES.map((s) => (
                    <MenuItem key={s} onSelect={() => stage.mutate(s)} disabled={t.tracked_stage === s}>
                      {STAGE_LABELS[s]}
                    </MenuItem>
                  ))}
                </MenuContent>
              </Menu>
            )}
            <FavouriteButton t={t} />
          </div>
          <div className="grid grid-cols-3 gap-1 border-t border-border pt-2">
            <Menu>
              <MenuTrigger asChild>
                <Button variant="ghost" size="sm" loading={!!busy}>
                  <Download /> Export
                </Button>
              </MenuTrigger>
              <MenuContent>
                <MenuItem onSelect={() => dl("zip")}>
                  <FileArchive /> All documents (.zip)
                </MenuItem>
                <MenuItem onSelect={() => dl("xlsx")}>
                  <FileSpreadsheet /> Excel summary
                </MenuItem>
                <MenuItem onSelect={() => dl("pdf")}>
                  <Files /> PDF summary
                </MenuItem>
              </MenuContent>
            </Menu>
            <Button variant="ghost" size="sm" onClick={() => setShareOpen(true)}>
              <Mail /> Share
            </Button>
            {canEdit ? (
              <Button variant="ghost" size="sm" onClick={() => setAssignOpen(true)} title={t.tracking?.owner ? `Assigned to ${t.tracking.owner.name}` : undefined}>
                <UserPlus /> {t.tracking?.owner ? t.tracking.owner.name.split(" ")[0] : "Assign"}
              </Button>
            ) : (
              <span />
            )}
          </div>
        </Card>
      </header>

      {t.duplicates.length > 0 && (
        <Card className="flex flex-wrap items-center gap-2 border-info/40 bg-info-soft px-4 py-2.5 text-sm text-info-text">
          <Files className="size-4" aria-hidden /> Also published on:
          {t.duplicates.map((d) => (
            <a key={d.id} href={d.source_url} target="_blank" rel="noreferrer" className="font-medium underline">
              {d.portal.name}
            </a>
          ))}
          <span className="text-xs opacity-80">({t.duplicates[0].reason})</span>
        </Card>
      )}

      <Tabs value={tab} onValueChange={setTab}>
        <div className="overflow-x-auto">
          <TabsList aria-label="Tender sections">
            {tabs.map((x) => (
              <TabsTrigger key={x.v} value={x.v}>
                {x.l}
              </TabsTrigger>
            ))}
          </TabsList>
        </div>
        <TabsContent value="overview"><OverviewTab t={t} /></TabsContent>
        <TabsContent value="eligibility"><EligibilityTab t={t} /></TabsContent>
        <TabsContent value="documents"><DocumentsTab t={t} /></TabsContent>
        <TabsContent value="corrigenda"><CorrigendaTab t={t} /></TabsContent>
        <TabsContent value="boq"><BoqTab t={t} /></TabsContent>
        <TabsContent value="results"><ResultsTab t={t} /></TabsContent>
        <TabsContent value="similar"><SimilarTab t={t} /></TabsContent>
        <TabsContent value="activity"><ActivityTab t={t} /></TabsContent>
      </Tabs>

      <ShareDialog tenderId={t.id} open={shareOpen} onOpenChange={setShareOpen} />
      <AssignDialog tenderId={t.id} open={assignOpen} onOpenChange={setAssignOpen} onDone={() => qc.invalidateQueries({ queryKey: ["tender", id] })} />
    </div>
  );
}

export default function TenderDetailPage() {
  return (
    <Suspense>
      <TenderDetail />
    </Suspense>
  );
}

function RelevanceMenu({ id, value, byUser }: { id: string; value: boolean | null; byUser: boolean }) {
  const qc = useQueryClient();
  const set = useMutation({
    mutationFn: (relevant: boolean | null) => api.post(`/tenders/${id}/relevance`, { relevant }),
    onSuccess: (_r, relevant) => {
      toast.success(relevant === false ? "Marked not relevant" : relevant ? "Marked relevant" : "Verdict cleared", {
        description: relevant === false ? "It will be left out of alert e-mails." : undefined,
      });
      qc.invalidateQueries({ queryKey: ["tender", id] });
      qc.invalidateQueries({ queryKey: ["tenders"] });
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  return (
    <Menu>
      <MenuTrigger asChild>
        <Button variant="ghost" size="sm" className="h-6 px-2 text-xs" loading={set.isPending}>
          Relevant? <ChevronDown />
        </Button>
      </MenuTrigger>
      <MenuContent align="start">
        <MenuLabel>Is this tender for us?</MenuLabel>
        <MenuItem disabled={value === true && byUser} onSelect={() => set.mutate(true)}>
          Yes, relevant
        </MenuItem>
        <MenuItem disabled={value === false && byUser} onSelect={() => set.mutate(false)}>
          No — leave it out of alerts
        </MenuItem>
        {value !== null && <MenuItem onSelect={() => set.mutate(null)}>Clear verdict</MenuItem>}
      </MenuContent>
    </Menu>
  );
}
