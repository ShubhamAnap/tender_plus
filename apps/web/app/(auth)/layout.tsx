import { BarChart3, BellRing, ShieldCheck } from "lucide-react";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid min-h-dvh lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
      {/* Brand panel */}
      <aside className="relative hidden overflow-hidden bg-[#0B3D39] p-10 text-white lg:flex lg:flex-col">
        <div className="flex items-center gap-2.5">
          <svg viewBox="0 0 64 64" className="size-9" aria-hidden>
            <rect width="64" height="64" rx="14" fill="#0F766E" />
            <path d="M10 34h10l5-12 8 24 6-16 4 4h11" fill="none" stroke="#fff" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" />
            <circle cx="51" cy="18" r="5" fill="#F59E0B" />
          </svg>
          <span className="text-lg font-semibold tracking-tight">TenderPulse</span>
        </div>
        <div className="mt-auto max-w-md">
          <p className="text-2xl font-semibold leading-tight tracking-tight">Every UPS, battery &amp; solar tender in India — before your competitors see it.</p>
          <ul className="mt-8 space-y-4 text-base text-teal-50/90">
            <li className="flex gap-3">
              <BellRing className="mt-0.5 size-5 shrink-0 text-amber-400" aria-hidden /> Keyword alerts from GeM, CPPP, state NIC portals and agencies.
            </li>
            <li className="flex gap-3">
              <BarChart3 className="mt-0.5 size-5 shrink-0 text-amber-400" aria-hidden /> L1/L2/L3 results, competitor win rates and price history.
            </li>
            <li className="flex gap-3">
              <ShieldCheck className="mt-0.5 size-5 shrink-0 text-amber-400" aria-hidden /> Every record links back to the official portal.
            </li>
          </ul>
          <p className="mt-10 text-sm text-teal-100/70">Internal tool · Enertech UPS Pvt Ltd</p>
        </div>
        <svg className="pointer-events-none absolute -right-24 -top-24 size-96 text-teal-500/20" viewBox="0 0 200 200" aria-hidden>
          <circle cx="100" cy="100" r="98" fill="none" stroke="currentColor" strokeWidth="2" />
          <circle cx="100" cy="100" r="70" fill="none" stroke="currentColor" strokeWidth="2" />
          <circle cx="100" cy="100" r="42" fill="none" stroke="currentColor" strokeWidth="2" />
        </svg>
      </aside>
      <main className="flex items-center justify-center p-6">{children}</main>
    </div>
  );
}
