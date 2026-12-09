/**
 * TenderPulse design tokens (master plan §9). Shared by web (Tailwind v4) and mobile (NativeWind, Phase 7).
 * CSS custom properties live in tokens.css; this file exposes the same values to JS (charts, mobile).
 */
export const colors = {
  primary: "#0F766E",
  primaryHover: "#115E59",
  accent: "#F59E0B",
  slate: {
    50: "#F8FAFC", 100: "#F1F5F9", 200: "#E2E8F0", 300: "#CBD5E1", 400: "#94A3B8",
    500: "#64748B", 600: "#475569", 700: "#334155", 800: "#1E293B", 900: "#0F172A",
  },
  light: { background: "#F8FAFC", card: "#FFFFFF" },
  dark: { background: "#0B1220", card: "#111827" },
  status: { success: "#16A34A", warning: "#D97706", danger: "#DC2626", info: "#2563EB" },
  rank: { l1: "#CA8A04", l2: "#64748B", l3: "#B45309" },
} as const;

/** Categorical chart order (validated for CVD separation, light + dark). Never cycle; fold extras into "Other". */
export const chartSeries = {
  light: ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"],
  dark: ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"],
} as const;

export const typography = {
  sans: "Inter",
  mono: "JetBrains Mono",
  sizes: [12, 13, 14, 16, 20, 24, 30] as const,
  body: 14,
} as const;

export const radius = { card: 10, input: 8 } as const;
export const spacingUnit = 4;
export const contentMaxWidth = 1440;
export const motionMs = { fast: 150, normal: 200 } as const;

/** Deadline chip thresholds in days (§9). */
export const deadlineThresholds = { urgent: 3, soon: 7 } as const;
