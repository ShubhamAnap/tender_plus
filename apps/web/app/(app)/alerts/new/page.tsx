"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { EMPTY_PROFILE, ProfileForm, profileFromExplorer } from "@/components/alerts/profile-form";
import { Forbidden, PageHeader } from "@/components/ui/states";
import { useCanEdit } from "@/lib/auth";

function NewAlert() {
  const from = useSearchParams().get("from");
  const canEdit = useCanEdit();
  if (!canEdit) return <Forbidden />;
  const prefill = profileFromExplorer(from);
  return (
    <div className="flex flex-col gap-5">
      <PageHeader title="New alert" description={from ? "Pre-filled from your Explorer filters — check the live preview on the right." : "Pick keywords and filters; the preview updates as you type."} />
      <ProfileForm initial={{ ...EMPTY_PROFILE, ...prefill }} />
    </div>
  );
}

export default function NewAlertPage() {
  return (
    <Suspense>
      <NewAlert />
    </Suspense>
  );
}
