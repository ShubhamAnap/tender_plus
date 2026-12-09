"use client";

import type { Lookups, TenderListItem, TrackingOut } from "@tenderpulse/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useSyncExternalStore } from "react";
import { toast } from "sonner";
import { api } from "./api";
import { useAuth } from "./auth";

export function useLookups() {
  const { status } = useAuth();
  return useQuery({
    queryKey: ["lookups"],
    queryFn: () => api.get<Lookups>("/meta/lookups"),
    enabled: status === "authenticated",
    staleTime: 60_000,
  });
}

export function errMsg(e: unknown) {
  return e instanceof Error ? e.message : "Something went wrong";
}

/** Track / untrack a tender with optimistic toasts; invalidates tender lists. */
export function useTrack() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (t: Pick<TenderListItem, "id" | "tracking_id">) => {
      if (t.tracking_id) {
        await api.del(`/tracking/${t.tracking_id}`);
        return null;
      }
      return api.post<TrackingOut>(`/tenders/${t.id}/track`, {});
    },
    onSuccess: (res) => {
      toast.success(res ? "Added to Bid Tracker" : "Removed from Bid Tracker");
      qc.invalidateQueries({ queryKey: ["tenders"] });
      qc.invalidateQueries({ queryKey: ["tender"] });
      qc.invalidateQueries({ queryKey: ["tracking"] });
      qc.invalidateQueries({ queryKey: ["overview"] });
    },
    onError: (e) => toast.error(errMsg(e)),
  });
}

export function useFavourite() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (t: Pick<TenderListItem, "id" | "is_favourite">) =>
      t.is_favourite ? api.del(`/tenders/${t.id}/favourite`) : api.post(`/tenders/${t.id}/favourite`),
    onSuccess: (_r, t) => {
      toast.success(t.is_favourite ? "Removed from favourites" : "Added to favourites");
      qc.invalidateQueries({ queryKey: ["tenders"] });
      qc.invalidateQueries({ queryKey: ["tender"] });
    },
    onError: (e) => toast.error(errMsg(e)),
  });
}

type Handler = (e: KeyboardEvent) => void;

function isTyping(e: KeyboardEvent) {
  const el = e.target as HTMLElement | null;
  if (!el) return false;
  const tag = el.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable;
}

/**
 * Single-key shortcuts (§9): j/k, Enter, t, e, f, /, ?. Ignored while typing or with modifiers,
 * and while a dialog is open (Radix sets aria-hidden on the app root).
 */
export function useHotkeys(map: Record<string, Handler>, enabled = true) {
  const ref = useRef(map);
  ref.current = map;
  useEffect(() => {
    if (!enabled) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey || isTyping(e)) return;
      if (document.querySelector("[role=dialog][data-state=open], [role=alertdialog][data-state=open]")) return;
      const h = ref.current[e.key];
      if (h) {
        e.preventDefault();
        h(e);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [enabled]);
}

/** True below the `md` breakpoint (768 px). Server render assumes desktop. */
export function useIsMobile(query = "(max-width: 767px)") {
  return useSyncExternalStore(
    (cb) => {
      const m = window.matchMedia(query);
      m.addEventListener("change", cb);
      return () => m.removeEventListener("change", cb);
    },
    () => window.matchMedia(query).matches,
    () => false,
  );
}
