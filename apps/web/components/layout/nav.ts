import {
  BarChart3,
  Bell,
  BookmarkCheck,
  Database,
  FileSearch,
  Inbox,
  LayoutDashboard,
  Settings,
  Trophy,
  Users,
} from "lucide-react";

export const NAV = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/tenders", label: "Tenders", icon: FileSearch },
  { href: "/alerts", label: "My Alerts", icon: Bell },
  { href: "/tracker", label: "Bid Tracker", icon: BookmarkCheck },
  { href: "/results", label: "Results", icon: Trophy },
  { href: "/competitors", label: "Competitors", icon: Users },
  { href: "/analytics", label: "Analytics", icon: BarChart3 },
  { href: "/results-queue", label: "Results Queue", icon: Inbox, badge: "queue" as const },
  { href: "/sources", label: "Sources", icon: Database },
  { href: "/settings", label: "Settings", icon: Settings },
] as const;

export const MOBILE_NAV = ["/dashboard", "/tenders", "/tracker", "/alerts"] as const;
