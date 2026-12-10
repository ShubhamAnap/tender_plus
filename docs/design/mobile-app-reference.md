# Mobile app design reference (from the owner, 2026-12-10)

The owner shared three mockup boards of the EnerTech "Tender Alert & Web Scraper" mobile app and asked that the
mobile app (Phase 7) and UI/UX work follow them. The original images are next to this file:
`EnerTech Tender App UI Storyboard.png`, `EnerTech Tender Intelligence App Mockup.png`,
`EnerTech TenderAlert App Showcase.png`. This note describes them so the intent is never lost.

## Look and feel
- Deep navy header band (≈ #0B2A5B → #12357A) with white title text, back arrow left, search / share / bookmark icons right.
- White cards on a very light grey page, 12–16 px radius, soft shadow; bright royal-blue primary (#1E4FD8-ish) for
  active pills, buttons and the active bottom-tab.
- Status pills: green "Open" / "New", amber "Closing Soon", blue "In Progress", green "Shortlisted"; relevance shown as a
  green "96% Match" / "Relevance: 98%" pill. Amounts in bold ₹ (₹4.90 Cr, ₹9,80,000), dates with a calendar icon "Closes: 28 Jan 2027".
- Product tags as small soft-blue chips (SHI, BESS, PCS, Online UPS, Energy Storage).
- Thin coloured left border on tender cards (orange/purple/green) to group by product.
- Bottom navigation, 5 tabs: **Home · Tenders · Scraper · Alerts · More** (active tab = filled blue icon + label pill).

## Screens
1. **Splash / onboarding** — EnerTech logo ("UPS | Solar | BESS | Power Solutions"), "Tender Alert & Web Scraper",
   tagline "Discover • Track • Analyze • Win", illustration (laptop + tender docs + gavel), white "Get Started →" button.
2. **Home / Dashboard** — greeting "Good Morning, <name> 👋", subtitle, search bar with filter icon; quick tiles
   (All Tenders, AI Matched, Saved, Scraper, Alerts, Settings); KPI cards with week-on-week change (1,248 Total tenders +12%,
   186/326 AI matched +28%, 54/132 Saved +8%, 24–28 Closing soon / Due soon in red); "Tenders Trend (last 7 days)" bar chart
   with period dropdown; "Upcoming Deadlines" list with red "2 Days" chip.
3. **All Tenders** — search ("title, ID, department…"), filter chips All Sectors / All States / Value / More filters,
   count "1,248 Tenders Found", sort "Newest"; segmented All / Open / Closing Soon with counts; cards: title, buyer + state,
   value, closing date, status pill, bookmark/star, product tags.
4. **AI Matched Tenders** — banner "AI Product Matching — tenders matched with EnerTech product portfolio using AI";
   KPI row (186 Matched, 32 High priority, 68 >80% match); segments All / High / Medium; cards with big relevance %.
5. **Tender Details** — title, buyer, Tender ID, "AI Match 96%" pill; three stat tiles (Tender Value, EMD, Closing Date);
   tabs Overview / Documents / Eligibility / More info; overview text; rows with icons: Estimated value, EMD (% of value),
   Submission deadline, Bid opening, Eligibility, Scope of work, Bid type, Location, Product fit;
   expandable rows Eligibility Criteria / Scope of Work / Key Documents (n, download) / Important Dates;
   bottom buttons "Save Tender" (outline) + "Download Documents" or full-width "View Tender on Portal ↗".
6. **Saved Tenders** — segments Shortlisted / In Progress / Won (or All / Open / Closing soon / Closed) with counts;
   cards with stage pill, match %, product tag, kebab menu.
7. **Scraper Management** — status card "All Scrapers Running · Next run 02:00 PM" with pause button and on/off toggle;
   KPIs Active portals / Paused / Errors / 98% Success; "Configured Portals" list (GeM, UPNEDA, CREDA, MNRE, State portals)
   with logo, last run time, tenders found, Active pill or toggle, "+ Add Portal".
8. **Scraper Logs** — filters (All portals, Last 7 days, All/Success/Failed); KPIs Total runs / Success / Failed;
   run rows with green tick or red error, "GeM – 156 tenders found", timestamp, count badge, retry icon,
   failure reason (e.g. "Connection timeout", "HTTP Timeout"); "Last 7 days summary" (runs, tenders, success rate).
9. **Alerts & Notifications** — segments All / Tenders / Scraper / System; grouped Today / Yesterday; items: New
   high-match tender (95%), Tender closing soon, Scraper completed, New matched tenders, Tender document updated,
   Weekly summary ready; unread red dot; settings gear in header.
10. **Keywords & Rules** — tabs Keywords / Matching Rules / Exclusions; product keyword chips with × and "+ Add Keyword";
    exclusion chips (AMC only, Manpower, Civil Work, Consultancy, Training); matching configuration: minimum relevance
    slider (70%), checkboxes "only show tenders matching our products", "include similar keywords & synonyms",
    "notify for high relevance (≥ 90%)", AI relevance matching toggle, minimum tender value (₹50 lakh), location preference.
11. **Settings** — list rows with icon + subtitle + chevron: Profile & Company, Scraping Schedule ("every 4 hours" /
    "daily 08:00 AM, 02:00 PM"), Alert/Notification preferences (e-mail, push, WhatsApp, closing alerts), Integrations
    (e-mail Gmail/Outlook, Google Drive, webhook, CRM future), User & Team, Data & Storage, App preferences
    (theme, language, currency), About (version).

## How to use this
- Mobile app (Phase 7): follow these screens and the 5-tab navigation.
- Web app: reuse the ideas where they fit (dashboard KPIs with trend, AI-match %, scraper status card + logs,
  grouped notifications, keyword chips with exclusions, settings list) while keeping the web design system.
- Names/numbers in the mockups are placeholders, not data.
