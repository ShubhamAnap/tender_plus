"use client";

import type { AskOut } from "@tenderpulse/api-client";
import { useMutation } from "@tanstack/react-query";
import { ArrowRight, Send, Sparkles } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { DeadlineChip, DemoBadge } from "@/components/tenders/chips";
import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/overlays";
import { Badge } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { errMsg } from "@/lib/hooks";
import { inrShort } from "@/lib/format";

const EXAMPLES = [
  "UPS tenders above ₹50 L in UP closing this week",
  "यूपी में 10 लाख से ऊपर के बैटरी टेंडर",
  "solar tenders jharkhand me is mahine",
  "non-GeM lithium above 1 cr",
];

interface Turn {
  q: string;
  a?: AskOut;
  error?: string;
}

/** Addendum A12 — "Ask TenderPulse". Phase 0: rule-based interpreter on real data; Phase 3: Claude tool calls. */
export function AssistantPanel({ open, onOpenChange, initial }: { open: boolean; onOpenChange: (o: boolean) => void; initial?: string }) {
  const [q, setQ] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const bottom = useRef<HTMLDivElement>(null);
  const ask = useMutation({
    mutationFn: (question: string) => api.post<AskOut>("/assistant/ask", { question }),
  });

  const send = (question: string) => {
    const text = question.trim();
    if (!text) return;
    setQ("");
    setTurns((t) => [...t, { q: text }]);
    ask.mutate(text, {
      onSuccess: (a) => setTurns((t) => t.map((x, i) => (i === t.length - 1 ? { ...x, a } : x))),
      onError: (e) => setTurns((t) => t.map((x, i) => (i === t.length - 1 ? { ...x, error: errMsg(e) } : x))),
    });
  };

  useEffect(() => {
    if (open && initial) send(initial);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, initial]);
  useEffect(() => bottom.current?.scrollIntoView({ behavior: "smooth" }), [turns]);

  return (
    <Sheet
      open={open}
      onOpenChange={onOpenChange}
      title="Ask TenderPulse"
      description={
        <span className="flex flex-wrap items-center gap-1.5">
          Search in English, Hindi or Hinglish.
          <Badge tone="accent">Phase 0 · rule-based demo — Claude arrives in Phase 3</Badge>
        </span>
      }
      footer={
        <form
          className="flex w-full items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            send(q);
          }}
        >
          <label htmlFor="assistant-q" className="sr-only">
            Your question
          </label>
          <input
            id="assistant-q"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="e.g. UPS tenders above ₹50 L in UP closing this week"
            className="h-10 flex-1 rounded-[var(--radius-input)] border border-input bg-card px-3 text-base outline-none focus-visible:outline-2 focus-visible:outline-ring"
            autoFocus
          />
          <Button type="submit" variant="primary" size="icon" aria-label="Ask" loading={ask.isPending}>
            {!ask.isPending && <Send />}
          </Button>
        </form>
      }
    >
      {turns.length === 0 && (
        <div className="flex flex-col gap-3">
          <div className="flex items-center gap-2 text-muted-foreground">
            <Sparkles className="size-4 text-primary-text" /> Try one of these:
          </div>
          {EXAMPLES.map((ex) => (
            <button
              key={ex}
              type="button"
              onClick={() => send(ex)}
              className="rounded-[var(--radius-input)] border border-border px-3 py-2 text-left text-base hover:bg-muted cursor-pointer"
            >
              {ex}
            </button>
          ))}
        </div>
      )}
      <div className="flex flex-col gap-5">
        {turns.map((t, i) => (
          <div key={i} className="flex flex-col gap-2">
            <div className="self-end rounded-2xl rounded-br-sm bg-primary px-3 py-2 text-base text-primary-foreground">{t.q}</div>
            {t.error && <p className="text-sm text-danger-text">{t.error}</p>}
            {!t.a && !t.error && <p className="text-sm text-muted-foreground">Thinking…</p>}
            {t.a && (
              <div className="rounded-2xl rounded-bl-sm border border-border bg-background px-3 py-2.5">
                <p className="text-base">{t.a.answer}</p>
                {Object.keys(t.a.interpreted).length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1">
                    {Object.entries(t.a.interpreted).map(([k, v]) => (
                      <Badge key={k} tone="outline">
                        {k.replace(/_/g, " ")}: {Array.isArray(v) ? v.join(", ") : typeof v === "number" ? inrShort(v) : String(v)}
                      </Badge>
                    ))}
                  </div>
                )}
                <ul className="mt-3 divide-y divide-border">
                  {t.a.tenders.map((x) => (
                    <li key={x.id} className="py-2">
                      <Link href={`/tenders/${x.id}`} onClick={() => onOpenChange(false)} className="block hover:text-primary-text">
                        <span className="line-clamp-2 text-sm font-medium">{x.title}</span>
                      </Link>
                      <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                        <span>{x.buyer?.name ?? "—"}</span>
                        <span className="num">{inrShort(x.tender_value)}</span>
                        <DeadlineChip iso={x.bid_end_at} status={x.status} />
                        <DemoBadge show={x.is_demo} />
                      </div>
                    </li>
                  ))}
                </ul>
                {t.a.total > 0 && (
                  <Button asChild variant="link" size="sm" className="mt-1">
                    <Link href={t.a.explore_url} onClick={() => onOpenChange(false)}>
                      Open all {t.a.total} in Explorer <ArrowRight />
                    </Link>
                  </Button>
                )}
              </div>
            )}
          </div>
        ))}
        <div ref={bottom} />
      </div>
    </Sheet>
  );
}
