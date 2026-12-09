"use client";

import { Bell, Building2, Database, KeyRound, Palette, Plug, ScrollText, Tags, UserRound, Users } from "lucide-react";
import { parseAsString, useQueryState } from "nuqs";
import { Suspense } from "react";
import {
  AppearanceSection,
  AuditSection,
  CompanySection,
  DataSection,
  IntegrationsSection,
  KeywordsSection,
  NotificationsSection,
  ProfileSection,
  TeamSection,
} from "@/components/settings/sections";
import { PageHeader } from "@/components/ui/states";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";

function SettingsInner() {
  const { can } = useAuth();
  const admin = can("admin");
  const manager = can("admin", "manager");
  const [section, setSection] = useQueryState("section", parseAsString.withDefault("profile"));
  const sections = [
    { id: "profile", label: "Profile", icon: UserRound, show: true },
    { id: "notifications", label: "Notifications", icon: Bell, show: true },
    { id: "appearance", label: "Appearance", icon: Palette, show: true },
    { id: "company", label: "Company profile", icon: Building2, show: true },
    { id: "keywords", label: "Keyword dictionary", icon: Tags, show: true },
    { id: "team", label: "Team & roles", icon: Users, show: admin },
    { id: "integrations", label: "Integrations", icon: Plug, show: admin },
    { id: "data", label: "Data & export", icon: Database, show: true },
    { id: "audit", label: "Audit log", icon: ScrollText, show: admin },
  ].filter((s) => s.show);
  const active = sections.some((s) => s.id === section) ? section : "profile";

  return (
    <div className="flex flex-col gap-5">
      <PageHeader title="Settings" />
      <div className="flex flex-col gap-6 lg:flex-row">
        <nav aria-label="Settings sections" className="lg:w-56 lg:shrink-0">
          <ul className="flex gap-1 overflow-x-auto lg:flex-col">
            {sections.map((s) => (
              <li key={s.id}>
                <button
                  type="button"
                  onClick={() => setSection(s.id === "profile" ? null : s.id)}
                  aria-current={active === s.id ? "page" : undefined}
                  className={cn(
                    "flex w-full items-center gap-2.5 rounded-[var(--radius-input)] px-3 py-2 text-left text-sm whitespace-nowrap hover:bg-muted",
                    active === s.id && "bg-primary-soft font-medium text-primary-text hover:bg-primary-soft",
                  )}
                >
                  <s.icon className="size-4" aria-hidden />
                  {s.label}
                </button>
              </li>
            ))}
          </ul>
          {!admin && (
            <p className="mt-4 hidden items-start gap-2 text-xs text-muted-foreground lg:flex">
              <KeyRound className="mt-0.5 size-3.5 shrink-0" aria-hidden /> Team, integrations and audit log are visible to admins.
            </p>
          )}
        </nav>
        <div className="min-w-0 flex-1 lg:max-w-4xl">
          {active === "profile" && <ProfileSection />}
          {active === "notifications" && <NotificationsSection />}
          {active === "appearance" && <AppearanceSection />}
          {active === "company" && <CompanySection canWrite={manager} />}
          {active === "keywords" && <KeywordsSection canWrite={manager} />}
          {active === "team" && <TeamSection />}
          {active === "integrations" && <IntegrationsSection />}
          {active === "data" && <DataSection canWrite={manager} />}
          {active === "audit" && <AuditSection />}
        </div>
      </div>
    </div>
  );
}

export default function SettingsPage() {
  return (
    <Suspense>
      <SettingsInner />
    </Suspense>
  );
}
