"use client";

import { useQuery } from "@tanstack/react-query";
import type { SourceOut } from "@tenderpulse/api-client";
import { BadgeCheck, Bot, Database, FlaskConical, Keyboard, ShieldCheck, Timer } from "lucide-react";
import Link from "next/link";
import { SHORTCUTS } from "@/components/layout/app-shell";
import { Card, CardContent, CardHeader, CardTitle, Kbd } from "@/components/ui/primitives";
import { PageHeader } from "@/components/ui/states";
import { api } from "@/lib/api";
import { FAMILY_LABELS } from "@/lib/format";

export default function HelpPage() {
  const sources = useQuery({ queryKey: ["sources"], queryFn: () => api.get<SourceOut[]>("/sources") });
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Help" description="Keyboard shortcuts and how TenderPulse collects and verifies data." />
      <div className="grid gap-6 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Database className="size-4" aria-hidden /> How data is collected
            </CardTitle>
          </CardHeader>
          <CardContent className="prose-sm flex flex-col gap-4 text-sm leading-relaxed">
            <section>
              <h2 className="font-semibold">Sources</h2>
              <p className="text-muted-foreground">
                Tenders are read from public procurement portals — GeM, CPPP (eprocure.gov.in), state NIC e-procurement portals and agency sites such as SECI, UPNEDA and JREDA. Each
                portal has a schedule (usually every 2–4 hours) and a health status on the{" "}
                <Link href="/sources" className="font-medium text-primary-text hover:underline">
                  Sources
                </Link>{" "}
                page.
              </p>
              {sources.data && (
                <ul className="mt-2 flex flex-wrap gap-1.5">
                  {sources.data.map((s) => (
                    <li key={s.id} className="rounded-md border border-border px-2 py-0.5 text-xs">
                      {s.name} <span className="text-muted-foreground">· {FAMILY_LABELS[s.family] ?? s.family}</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
            <section>
              <h2 className="flex items-center gap-1.5 font-semibold">
                <BadgeCheck className="size-4 text-success-text" aria-hidden /> Verification
              </h2>
              <ul className="list-disc space-y-1 pl-5 text-muted-foreground">
                <li>Every tender links to the official portal page (“Official portal”). Always confirm dates and documents there before bidding.</li>
                <li>“Last verified” shows when we last re-read the listing. Changes to dates, EMD or BOQ are recorded as corrigenda with old → new values.</li>
                <li>The same tender on several portals (e.g. state NIC and CPPP) is detected and shown once, with “Also published on”.</li>
                <li>Values in ₹ are parsed from the portal text; amounts are shown in lakh/crore and all times are IST.</li>
              </ul>
            </section>
            <section>
              <h2 className="flex items-center gap-1.5 font-semibold">
                <ShieldCheck className="size-4 text-primary-text" aria-hidden /> CAPTCHA and logins
              </h2>
              <p className="text-muted-foreground">
                TenderPulse never solves CAPTCHAs automatically and never bypasses a login. Result pages that need one go to the{" "}
                <Link href="/results-queue" className="font-medium text-primary-text hover:underline">
                  Results Queue
                </Link>
                : a teammate opens the page, saves it and uploads it, and we parse the bidder table for review. We respect robots.txt and rate limits.
              </p>
            </section>
            <section>
              <h2 className="flex items-center gap-1.5 font-semibold">
                <Bot className="size-4 text-info-text" aria-hidden /> AI features
              </h2>
              <p className="text-muted-foreground">
                The assistant and eligibility extraction help you read faster — they are not a source of truth. Extracted fields show page references and a confidence score, and stay
                “Not verified” until someone checks them against the PDF.
              </p>
            </section>
            <section>
              <h2 className="flex items-center gap-1.5 font-semibold">
                <Timer className="size-4 text-warning-text" aria-hidden /> Alerts
              </h2>
              <p className="text-muted-foreground">
                Instant alerts go out within minutes of a crawl; digests at your chosen time. E-mail and in-app alerts are sent first — WhatsApp is optional and runs separately, so a
                slow or failed WhatsApp provider never delays anything else.
              </p>
            </section>
            <section className="rounded-[var(--radius-input)] bg-accent-soft p-3">
              <h2 className="flex items-center gap-1.5 font-semibold text-warning-text">
                <FlaskConical className="size-4" aria-hidden /> Demo data (Phase 0)
              </h2>
              <p className="text-warning-text">
                Rows marked DEMO are generated for testing the screens. Buyer names are real public bodies, but competitor names, prices and results are fictional. An admin can remove
                all of it with <code className="font-mono">python -m seed.wipe_demo</code>.
              </p>
            </section>
          </CardContent>
        </Card>
        <Card className="self-start">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Keyboard className="size-4" aria-hidden /> Keyboard shortcuts
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="divide-y divide-border">
              {SHORTCUTS.map(([k, d]) => (
                <li key={k} className="flex items-center justify-between gap-3 py-2 text-sm">
                  <span>{d}</span>
                  <span className="flex shrink-0 gap-1">
                    {k.split(" / ").map((x) => (
                      <Kbd key={x}>{x}</Kbd>
                    ))}
                  </span>
                </li>
              ))}
            </ul>
            <p className="mt-3 text-xs text-muted-foreground">
              Press <Kbd>?</Kbd> anywhere to see this list.
            </p>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
