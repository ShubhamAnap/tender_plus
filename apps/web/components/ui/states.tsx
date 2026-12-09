"use client";

import { ApiError } from "@tenderpulse/api-client";
import { AlertTriangle, Lock, RotateCw } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "./button";
import { Skeleton } from "./primitives";

/** Empty state with a small inline illustration and a clear action. */
export function EmptyState({
  title,
  description,
  action,
  icon,
  className,
}: {
  title: string;
  description?: string;
  action?: React.ReactNode;
  icon?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col items-center justify-center gap-3 px-6 py-12 text-center", className)}>
      <div className="relative">
        <svg width="96" height="72" viewBox="0 0 96 72" aria-hidden className="text-border">
          <rect x="10" y="14" width="64" height="48" rx="8" fill="currentColor" opacity=".5" />
          <rect x="22" y="6" width="64" height="48" rx="8" fill="var(--tp-card)" stroke="currentColor" strokeWidth="2" />
          <rect x="32" y="18" width="36" height="5" rx="2.5" fill="currentColor" />
          <rect x="32" y="29" width="44" height="4" rx="2" fill="currentColor" opacity=".6" />
          <rect x="32" y="38" width="28" height="4" rx="2" fill="currentColor" opacity=".6" />
        </svg>
        {icon && <div className="absolute -bottom-1 -right-2 flex size-8 items-center justify-center rounded-full bg-primary-soft text-primary-text [&_svg]:size-4">{icon}</div>}
      </div>
      <div>
        <p className="text-md font-semibold">{title}</p>
        {description && <p className="mt-1 max-w-md text-base text-muted-foreground">{description}</p>}
      </div>
      {action}
    </div>
  );
}

export function ErrorState({ error, onRetry, className }: { error: unknown; onRetry?: () => void; className?: string }) {
  if (error instanceof ApiError && error.status === 403) return <Forbidden className={className} />;
  const message = error instanceof Error ? error.message : "Something went wrong";
  return (
    <div role="alert" className={cn("flex flex-col items-center gap-3 px-6 py-10 text-center", className)}>
      <div className="flex size-10 items-center justify-center rounded-full bg-danger-soft text-danger-text">
        <AlertTriangle className="size-5" />
      </div>
      <div>
        <p className="font-semibold">Couldn&apos;t load this</p>
        <p className="mt-1 text-sm text-muted-foreground">{message}</p>
      </div>
      {onRetry && (
        <Button variant="secondary" size="sm" onClick={onRetry}>
          <RotateCw /> Retry
        </Button>
      )}
    </div>
  );
}

export function Forbidden({ className }: { className?: string }) {
  return (
    <div className={cn("flex flex-col items-center gap-3 px-6 py-12 text-center", className)}>
      <div className="flex size-10 items-center justify-center rounded-full bg-muted text-muted-foreground">
        <Lock className="size-5" />
      </div>
      <p className="font-semibold">You don&apos;t have access to this</p>
      <p className="text-sm text-muted-foreground">Ask an admin to change your role if you need it.</p>
    </div>
  );
}

export function TableSkeleton({ rows = 8, cols = 5 }: { rows?: number; cols?: number }) {
  return (
    <div className="divide-y divide-border" aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }).map((_, r) => (
        <div key={r} className="flex items-center gap-4 px-4 py-3">
          {Array.from({ length: cols }).map((_, c) => (
            <Skeleton key={c} className={cn("h-4", c === 0 ? "w-1/3" : "w-24")} />
          ))}
        </div>
      ))}
    </div>
  );
}

export function CardsSkeleton({ count = 4, className }: { count?: number; className?: string }) {
  return (
    <div className={cn("grid gap-4 sm:grid-cols-2 xl:grid-cols-4", className)} aria-busy="true" aria-label="Loading">
      {Array.from({ length: count }).map((_, i) => (
        <Skeleton key={i} className="h-28 rounded-[var(--radius-card)]" />
      ))}
    </div>
  );
}

export function PageHeader({
  title,
  description,
  actions,
  className,
}: {
  title: string;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-wrap items-end justify-between gap-3", className)}>
      <div className="min-w-0">
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-1 text-sm text-muted-foreground md:text-base">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}
