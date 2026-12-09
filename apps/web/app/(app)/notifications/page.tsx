"use client";

import type { NotificationPage } from "@tenderpulse/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlarmClock, Bell, BellRing, CheckCheck, GitCompareArrows, Info, Trophy } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { parseAsBoolean, parseAsInteger, parseAsString, useQueryStates } from "nuqs";
import { Suspense } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, Segmented, Switch } from "@/components/ui/primitives";
import { EmptyState, ErrorState, PageHeader, TableSkeleton } from "@/components/ui/states";
import { api } from "@/lib/api";
import { dateTime, relative } from "@/lib/format";
import { errMsg } from "@/lib/hooks";
import { cn } from "@/lib/utils";

const KIND_ICON: Record<string, React.ComponentType<{ className?: string }>> = {
  alert: BellRing,
  corrigendum: GitCompareArrows,
  deadline: AlarmClock,
  result: Trophy,
  system: Info,
};

function NotificationsInner() {
  const qc = useQueryClient();
  const router = useRouter();
  const [f, set] = useQueryStates({ kind: parseAsString.withDefault(""), unread: parseAsBoolean.withDefault(false), page: parseAsInteger.withDefault(1) }, { history: "replace" });
  const q = useQuery({
    queryKey: ["notifications", "page", f],
    queryFn: () => api.get<NotificationPage>("/notifications", { kind: f.kind, unread: f.unread || undefined, page: f.page, page_size: 30 }),
    placeholderData: (p) => p,
  });
  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["notifications"] });
    qc.invalidateQueries({ queryKey: ["lookups"] });
  };
  const readAll = useMutation({
    mutationFn: () => api.post("/notifications/read-all"),
    onSuccess: () => (toast.success("All marked as read"), invalidate()),
    onError: (e) => toast.error(errMsg(e)),
  });
  const read = useMutation({ mutationFn: (id: string) => api.post(`/notifications/${id}/read`), onSuccess: invalidate });
  const d = q.data;
  const pages = d ? Math.max(1, Math.ceil(d.total / d.page_size)) : 1;

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        title="Notifications"
        description={d ? `${d.unread} unread` : undefined}
        actions={
          <Button variant="secondary" onClick={() => readAll.mutate()} loading={readAll.isPending} disabled={!d?.unread}>
            <CheckCheck /> Mark all read
          </Button>
        }
      />
      <div className="flex flex-wrap items-center gap-3">
        <Segmented
          label="Type"
          value={f.kind || "all"}
          onChange={(v) => set({ kind: v === "all" ? null : v, page: null })}
          options={[
            { value: "all", label: "All" },
            { value: "alert", label: "Alerts" },
            { value: "corrigendum", label: "Corrigenda" },
            { value: "deadline", label: "Deadlines" },
            { value: "result", label: "Results" },
            { value: "system", label: "System" },
          ]}
        />
        <label className="flex items-center gap-2 text-sm">
          <Switch checked={f.unread} onCheckedChange={(v) => set({ unread: v || null, page: null })} aria-label="Unread only" /> Unread only
        </label>
      </div>
      {q.isError ? (
        <ErrorState error={q.error} onRetry={() => q.refetch()} />
      ) : !d ? (
        <TableSkeleton rows={8} cols={2} />
      ) : d.items.length === 0 ? (
        <EmptyState icon={<Bell className="size-6" />} title="You're all caught up" description="Alerts, corrigenda, deadline reminders and results appear here." />
      ) : (
        <Card>
          <ul className="divide-y divide-border">
            {d.items.map((n) => {
              const Icon = KIND_ICON[n.kind] ?? Info;
              const unread = !n.read_at;
              return (
                <li key={n.id}>
                  <button
                    type="button"
                    className={cn("flex w-full items-start gap-3 px-4 py-3 text-left hover:bg-muted/60", unread && "bg-primary-soft/30")}
                    onClick={() => {
                      if (unread) read.mutate(n.id);
                      if (n.link) router.push(n.link);
                    }}
                  >
                    <span className={cn("mt-0.5 rounded-md p-1.5", unread ? "bg-primary-soft text-primary-text" : "bg-muted text-muted-foreground")} aria-hidden>
                      <Icon className="size-4" />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className={cn("block text-sm", unread && "font-semibold")}>{n.title}</span>
                      {n.body && <span className="mt-0.5 line-clamp-2 block text-sm text-muted-foreground">{n.body}</span>}
                      <span className="mt-1 block text-xs text-muted-foreground" title={dateTime(n.created_at)}>
                        {relative(n.created_at)}
                      </span>
                    </span>
                    {unread && <span className="mt-2 size-2 shrink-0 rounded-full bg-primary" aria-label="Unread" />}
                  </button>
                </li>
              );
            })}
          </ul>
          {pages > 1 && (
            <div className="flex items-center justify-end gap-2 border-t border-border px-4 py-2">
              <Button variant="secondary" size="sm" disabled={f.page <= 1} onClick={() => set({ page: f.page - 1 })}>
                Previous
              </Button>
              <span className="text-xs text-muted-foreground">
                Page {f.page} of {pages}
              </span>
              <Button variant="secondary" size="sm" disabled={f.page >= pages} onClick={() => set({ page: f.page + 1 })}>
                Next
              </Button>
            </div>
          )}
        </Card>
      )}
      <p className="text-xs text-muted-foreground">
        Change what you receive in{" "}
        <Link href="/settings?section=notifications" className="font-medium text-primary-text hover:underline">
          Settings → Notifications
        </Link>
        .
      </p>
    </div>
  );
}

export default function NotificationsPage() {
  return (
    <Suspense>
      <NotificationsInner />
    </Suspense>
  );
}
