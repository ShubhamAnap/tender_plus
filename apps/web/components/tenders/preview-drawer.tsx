"use client";

import type { TenderDetail } from "@tenderpulse/api-client";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, ExternalLink, FileText } from "lucide-react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/overlays";
import { Badge, Skeleton } from "@/components/ui/primitives";
import { ErrorState } from "@/components/ui/states";
import { api } from "@/lib/api";
import { dateTime, inr, inrShort, TENDER_TYPE_LABELS } from "@/lib/format";
import { FavouriteButton, TrackButton } from "./actions";
import { DeadlineChip, DemoBadge, PortalChip, RelevanceBadge, StageBadge, StatusBadge } from "./chips";

export function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-0.5 text-sm font-medium">{children}</dd>
    </div>
  );
}

export function useTender(id: string | null) {
  return useQuery({ queryKey: ["tender", id], queryFn: () => api.get<TenderDetail>(`/tenders/${id}`), enabled: !!id });
}

export function PreviewDrawer({ id, onOpenChange }: { id: string | null; onOpenChange: (o: boolean) => void }) {
  const q = useTender(id);
  const t = q.data;
  return (
    <Sheet
      open={!!id}
      onOpenChange={onOpenChange}
      title={t?.title ?? "Tender"}
      description={t ? `${t.buyer?.name ?? "—"}${t.ref_no ? ` · ${t.ref_no}` : ""}` : undefined}
      className="sm:max-w-xl"
      footer={
        t && (
          <div className="flex w-full flex-wrap items-center gap-2">
            <TrackButton t={t} size="md" withLabel />
            <FavouriteButton t={t} withLabel />
            <Button asChild variant="secondary">
              <a href={t.source_url} target="_blank" rel="noreferrer">
                Official portal <ExternalLink />
              </a>
            </Button>
            <Button asChild variant="primary" className="ml-auto">
              <Link href={`/tenders/${t.id}`}>
                Open full page <ArrowRight />
              </Link>
            </Button>
          </div>
        )
      }
    >
      {q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !t ? (
        <div className="flex flex-col gap-3">
          <Skeleton className="h-6 w-2/3" />
          <Skeleton className="h-24" />
          <Skeleton className="h-40" />
        </div>
      ) : (
        <div className="flex flex-col gap-5">
          <div className="flex flex-wrap items-center gap-2">
            <RelevanceBadge score={t.relevance_score} aiRelevant={t.ai_relevant} aiReason={t.ai_reason} />
            <StatusBadge status={t.status} />
            <PortalChip name={t.portal.name} family={t.portal.family} />
            <Badge tone="outline">{TENDER_TYPE_LABELS[t.tender_type] ?? t.tender_type}</Badge>
            {t.tracked_stage && <StageBadge stage={t.tracked_stage} />}
            <DemoBadge show={t.is_demo} />
          </div>
          <div className="flex items-center gap-3 rounded-[var(--radius-card)] bg-muted p-3">
            <DeadlineChip iso={t.bid_end_at} status={t.status} className="text-sm" />
            <span className="text-sm">Bid closes {dateTime(t.bid_end_at)}</span>
          </div>
          <dl className="grid grid-cols-2 gap-4">
            <Fact label="Tender value">
              <span className="num">{inr(t.tender_value)}</span>
            </Fact>
            <Fact label="EMD">
              <span className="num">{inr(t.emd_amount)}</span>
              {t.emd_exempt_msme && <Badge tone="success" className="ml-1.5">MSME exempt</Badge>}
            </Fact>
            <Fact label="Location">{[t.district, t.state].filter(Boolean).join(", ") || "—"}</Fact>
            <Fact label="Category">
              <span className="capitalize">{t.category}</span>
            </Fact>
            <Fact label="Published">{dateTime(t.published_at)}</Fact>
            <Fact label="Bid opening">{dateTime(t.bid_open_at)}</Fact>
            <Fact label="Startup exempt">{t.startup_exempt ? "Yes" : "No"}</Fact>
            <Fact label="Surety bond accepted">{t.surety_bond_allowed ? "Yes" : "No"}</Fact>
          </dl>
          {t.description && (
            <section>
              <h3 className="text-sm font-semibold">Description</h3>
              <p className="mt-1 line-clamp-6 text-sm whitespace-pre-line text-muted-foreground">{t.description}</p>
            </section>
          )}
          {t.product_tags.length > 0 && (
            <ul className="flex flex-wrap gap-1.5" aria-label="Product tags">
              {t.product_tags.map((p) => (
                <li key={p}>
                  <Badge tone="primary">{p}</Badge>
                </li>
              ))}
            </ul>
          )}
          <section>
            <h3 className="text-sm font-semibold">Documents ({t.documents.length})</h3>
            <ul className="mt-2 flex flex-col gap-1">
              {t.documents.slice(0, 5).map((d) => (
                <li key={d.id} className="flex items-center gap-2 text-sm">
                  <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                  <span className="truncate">{d.name}</span>
                  {d.pages && <span className="text-xs text-muted-foreground">{d.pages} pp</span>}
                </li>
              ))}
            </ul>
          </section>
          {(t.corrigenda.length > 0 || t.results.length > 0 || t.duplicates.length > 0) && (
            <ul className="flex flex-col gap-1 text-sm">
              {t.corrigenda.length > 0 && <li className="text-warning-text">⚠ {t.corrigenda.length} corrigendum update(s) — latest: {t.corrigenda[0].title}</li>}
              {t.results.length > 0 && (
                <li>
                  Results available — L1 {t.results.find((r) => r.rank === 1)?.bidder.name ?? "—"} at {inrShort(t.results.find((r) => r.rank === 1)?.quoted_price)}
                </li>
              )}
              {t.duplicates.length > 0 && <li className="text-muted-foreground">Also listed on {t.duplicates.map((d) => d.portal.name).join(", ")}</li>}
            </ul>
          )}
        </div>
      )}
    </Sheet>
  );
}
