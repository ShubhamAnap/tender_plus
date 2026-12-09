"use client";

import type { TenderListItem } from "@tenderpulse/api-client";
import { useMutation } from "@tanstack/react-query";
import { Bookmark, BookmarkCheck, Copy, ExternalLink, Heart, Send, UserPlus } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Field, Input, NativeSelect, Textarea } from "@/components/ui/input";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/overlays";
import { Tooltip } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { useCanEdit } from "@/lib/auth";
import { errMsg, useFavourite, useLookups, useTrack } from "@/lib/hooks";
import { cn } from "@/lib/utils";

type T = Pick<TenderListItem, "id" | "tracking_id" | "is_favourite" | "title" | "ref_no" | "source_url">;

export function TrackButton({ t, size = "icon-sm", withLabel }: { t: T; size?: "icon-sm" | "sm" | "md"; withLabel?: boolean }) {
  const track = useTrack();
  const canEdit = useCanEdit();
  const tracked = !!t.tracking_id;
  const label = tracked ? "Untrack" : "Track";
  const btn = (
    <Button
      variant={withLabel ? "secondary" : "ghost"}
      size={withLabel ? size : "icon-sm"}
      aria-label={withLabel ? (tracked ? "Tracked, click to untrack" : "Track tender") : `${label} tender`}
      aria-pressed={tracked}
      disabled={!canEdit}
      loading={track.isPending}
      onClick={(e) => {
        e.stopPropagation();
        track.mutate(t);
      }}
      className={cn(tracked && "text-primary-text")}
    >
      {!track.isPending && (tracked ? <BookmarkCheck className="fill-current" /> : <Bookmark />)}
      {withLabel && (tracked ? "Tracked" : "Track tender")}
    </Button>
  );
  return withLabel ? btn : <Tooltip content={`${label} (t)`}>{btn}</Tooltip>;
}

export function FavouriteButton({ t, withLabel }: { t: T; withLabel?: boolean }) {
  const fav = useFavourite();
  const on = !!t.is_favourite;
  return (
    <Tooltip content={on ? "Remove from favourites" : "Add to favourites"}>
      <Button
        variant={withLabel ? "secondary" : "ghost"}
        size={withLabel ? "md" : "icon-sm"}
        aria-label={on ? "Remove from favourites" : "Add to favourites"}
        aria-pressed={on}
        onClick={(e) => {
          e.stopPropagation();
          fav.mutate(t);
        }}
      >
        <Heart className={cn(on && "fill-danger text-danger")} />
        {withLabel && (on ? "Favourite" : "Favourite")}
      </Button>
    </Tooltip>
  );
}

export function QuickActions({ t }: { t: T }) {
  return (
    <div className="flex items-center gap-0.5">
      <TrackButton t={t} />
      <FavouriteButton t={t} />
      <Tooltip content="Open on official portal">
        <Button asChild variant="ghost" size="icon-sm" aria-label="Open on official portal">
          <a href={t.source_url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()}>
            <ExternalLink />
          </a>
        </Button>
      </Tooltip>
      <Tooltip content="Copy ref no">
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label="Copy reference number"
          onClick={(e) => {
            e.stopPropagation();
            navigator.clipboard.writeText(t.ref_no ?? "").then(() => toast.success("Ref no copied"));
          }}
        >
          <Copy />
        </Button>
      </Tooltip>
    </div>
  );
}

/** Addendum A11 — share a tender by e-mail. */
export function ShareDialog({ tenderId, open, onOpenChange }: { tenderId: string; open: boolean; onOpenChange: (o: boolean) => void }) {
  const lookups = useLookups();
  const [to, setTo] = useState("");
  const [message, setMessage] = useState("");
  const m = useMutation({
    mutationFn: () => api.post<{ sent_to: string[] }>(`/tenders/${tenderId}/share`, { to: to.split(/[,;\s]+/).filter(Boolean), message: message || null }),
    onSuccess: (r) => {
      toast.success(`Shared with ${r.sent_to.join(", ")}`);
      onOpenChange(false);
      setTo("");
      setMessage("");
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="Share tender by e-mail" description="Colleagues receive a tender card with links to TenderPulse and the official portal.">
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            m.mutate();
          }}
        >
          <Field label="To (comma-separated e-mails)" htmlFor="share-to">
            <Input id="share-to" list="share-users" value={to} onChange={(e) => setTo(e.target.value)} placeholder="name@company.com" required />
            <datalist id="share-users">
              {lookups.data?.users.map((u) => (
                <option key={u.id} value={u.email}>
                  {u.name}
                </option>
              ))}
            </datalist>
          </Field>
          <Field label="Message (optional)" htmlFor="share-msg">
            <Textarea id="share-msg" value={message} onChange={(e) => setMessage(e.target.value)} placeholder="Can you check the eligibility?" />
          </Field>
          <DialogFooter>
            <Button type="button" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={m.isPending}>
              <Send /> Send
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** Addendum A11 — assign a tender to a user (tracks it if needed). */
export function AssignDialog({ tenderId, open, onOpenChange, onDone }: { tenderId: string; open: boolean; onOpenChange: (o: boolean) => void; onDone?: () => void }) {
  const lookups = useLookups();
  const [userId, setUserId] = useState("");
  const [note, setNote] = useState("");
  const m = useMutation({
    mutationFn: () => api.post(`/tenders/${tenderId}/assign`, { user_id: userId, note: note || null }),
    onSuccess: () => {
      toast.success("Assigned");
      onOpenChange(false);
      onDone?.();
    },
    onError: (e) => toast.error(errMsg(e)),
  });
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="Assign tender" description="The assignee becomes the tracker owner and gets a notification.">
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            m.mutate();
          }}
        >
          <Field label="Assign to" htmlFor="assign-user">
            <NativeSelect id="assign-user" value={userId} onChange={(e) => setUserId(e.target.value)} required>
              <option value="">Choose a user…</option>
              {lookups.data?.users.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.name} ({u.role})
                </option>
              ))}
            </NativeSelect>
          </Field>
          <Field label="Note (optional)" htmlFor="assign-note">
            <Textarea id="assign-note" value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
          <DialogFooter>
            <Button type="button" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={m.isPending}>
              <UserPlus /> Assign
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
