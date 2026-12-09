"use client";

import type { ProfileOut } from "@tenderpulse/api-client";
import { useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { ProfileForm } from "@/components/alerts/profile-form";
import { Skeleton } from "@/components/ui/primitives";
import { ErrorState, PageHeader } from "@/components/ui/states";
import { api } from "@/lib/api";

export default function EditAlertPage() {
  const { id } = useParams<{ id: string }>();
  const q = useQuery({ queryKey: ["alerts", "profile", id], queryFn: () => api.get<ProfileOut>(`/alerts/profiles/${id}`) });
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  if (!q.data) return <Skeleton className="h-96" />;
  const p = q.data;
  const { id: _id, user: _u, matches_7d: _m, last_sent_at: _l, created_at: _c, is_demo: _d, ...initial } = p;
  return (
    <div className="flex flex-col gap-5">
      <PageHeader title={`Edit “${p.name}”`} description={`Owned by ${p.user.name}`} />
      <ProfileForm key={p.id} initial={initial} existing={p} />
    </div>
  );
}
