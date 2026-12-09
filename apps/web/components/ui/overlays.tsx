"use client";

import { AlertDialog as AlertP, Dialog as DialogP, DropdownMenu as MenuP } from "radix-ui";
import { X } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "./button";

/* ---------------- Dialog ---------------- */
export const Dialog = DialogP.Root;
export const DialogTrigger = DialogP.Trigger;
export const DialogClose = DialogP.Close;

export function DialogContent({
  className,
  children,
  title,
  description,
  ...props
}: React.ComponentProps<typeof DialogP.Content> & { title: string; description?: string }) {
  return (
    <DialogP.Portal>
      <DialogP.Overlay className="fixed inset-0 z-50 bg-slate-950/50 animate-in" />
      <DialogP.Content
        className={cn(
          "fixed left-1/2 top-1/2 z-50 flex max-h-[90dvh] w-[calc(100%-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 flex-col rounded-[var(--radius-card)] border border-border bg-card shadow-xl animate-in outline-none",
          className,
        )}
        {...props}
      >
        <div className="flex items-start justify-between gap-4 border-b border-border px-5 py-4">
          <div>
            <DialogP.Title className="text-md font-semibold">{title}</DialogP.Title>
            {description ? (
              <DialogP.Description className="mt-0.5 text-sm text-muted-foreground">{description}</DialogP.Description>
            ) : (
              <DialogP.Description className="sr-only">{title}</DialogP.Description>
            )}
          </div>
          <DialogP.Close asChild>
            <Button variant="ghost" size="icon-sm" aria-label="Close">
              <X />
            </Button>
          </DialogP.Close>
        </div>
        <div className="overflow-y-auto px-5 py-4">{children}</div>
      </DialogP.Content>
    </DialogP.Portal>
  );
}

export function DialogFooter({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("-mx-5 -mb-4 mt-4 flex justify-end gap-2 border-t border-border px-5 py-3", className)} {...props} />;
}

/* ---------------- Sheet (side panel) ---------------- */
export function Sheet({
  open,
  onOpenChange,
  title,
  description,
  children,
  footer,
  className,
  side = "right",
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  title: string;
  description?: React.ReactNode;
  children: React.ReactNode;
  footer?: React.ReactNode;
  className?: string;
  side?: "right" | "left";
}) {
  return (
    <DialogP.Root open={open} onOpenChange={onOpenChange}>
      <DialogP.Portal>
        <DialogP.Overlay className="fixed inset-0 z-50 bg-slate-950/40 animate-in" />
        <DialogP.Content
          className={cn(
            "fixed top-0 z-50 flex h-dvh w-full max-w-xl flex-col border-border bg-card shadow-2xl animate-slide-in outline-none",
            side === "right" ? "right-0 border-l" : "left-0 border-r",
            className,
          )}
        >
          <div className="flex items-start justify-between gap-4 border-b border-border px-5 py-4">
            <div className="min-w-0">
              <DialogP.Title className="text-md font-semibold leading-snug">{title}</DialogP.Title>
              <DialogP.Description asChild={typeof description !== "string"} className="mt-1 text-sm text-muted-foreground">
                {description ? (typeof description === "string" ? description : <div>{description}</div>) : <span className="sr-only">{title}</span>}
              </DialogP.Description>
            </div>
            <DialogP.Close asChild>
              <Button variant="ghost" size="icon-sm" aria-label="Close panel">
                <X />
              </Button>
            </DialogP.Close>
          </div>
          <div className="flex-1 overflow-y-auto px-5 py-4">{children}</div>
          {footer && <div className="flex justify-end gap-2 border-t border-border px-5 py-3">{footer}</div>}
        </DialogP.Content>
      </DialogP.Portal>
    </DialogP.Root>
  );
}

/* ---------------- Confirm (destructive actions) ---------------- */
export function Confirm({
  open,
  onOpenChange,
  title,
  description,
  confirmLabel = "Confirm",
  danger,
  onConfirm,
  loading,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  title: string;
  description: string;
  confirmLabel?: string;
  danger?: boolean;
  onConfirm: () => void;
  loading?: boolean;
}) {
  return (
    <AlertP.Root open={open} onOpenChange={onOpenChange}>
      <AlertP.Portal>
        <AlertP.Overlay className="fixed inset-0 z-50 bg-slate-950/50 animate-in" />
        <AlertP.Content className="fixed left-1/2 top-1/2 z-50 w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-[var(--radius-card)] border border-border bg-card p-5 shadow-xl animate-in">
          <AlertP.Title className="text-md font-semibold">{title}</AlertP.Title>
          <AlertP.Description className="mt-2 text-base text-muted-foreground">{description}</AlertP.Description>
          <div className="mt-5 flex justify-end gap-2">
            <AlertP.Cancel asChild>
              <Button variant="secondary">Cancel</Button>
            </AlertP.Cancel>
            <Button variant={danger ? "danger" : "primary"} loading={loading} onClick={onConfirm}>
              {confirmLabel}
            </Button>
          </div>
        </AlertP.Content>
      </AlertP.Portal>
    </AlertP.Root>
  );
}

/* ---------------- Dropdown menu ---------------- */
export const Menu = MenuP.Root;
export const MenuTrigger = MenuP.Trigger;
export function MenuContent({ className, align = "end", ...props }: React.ComponentProps<typeof MenuP.Content>) {
  return (
    <MenuP.Portal>
      <MenuP.Content
        align={align}
        sideOffset={6}
        className={cn("z-50 min-w-48 rounded-[var(--radius-card)] border border-border bg-card p-1 shadow-lg animate-in", className)}
        {...props}
      />
    </MenuP.Portal>
  );
}
export function MenuItem({ className, ...props }: React.ComponentProps<typeof MenuP.Item>) {
  return (
    <MenuP.Item
      className={cn(
        "flex cursor-pointer select-none items-center gap-2 rounded-md px-2 py-1.5 text-base outline-none data-[highlighted]:bg-muted data-[disabled]:opacity-50 [&_svg]:size-4 [&_svg]:text-muted-foreground",
        className,
      )}
      {...props}
    />
  );
}
export function MenuCheckboxItem({ className, children, ...props }: React.ComponentProps<typeof MenuP.CheckboxItem>) {
  return (
    <MenuP.CheckboxItem
      className={cn("flex cursor-pointer select-none items-center gap-2 rounded-md px-2 py-1.5 text-base outline-none data-[highlighted]:bg-muted", className)}
      onSelect={(e) => e.preventDefault()}
      {...props}
    >
      <span className="flex size-4 items-center justify-center rounded border border-input data-[state=checked]:bg-primary">
        <MenuP.ItemIndicator>
          <span className="block size-2 rounded-sm bg-primary" />
        </MenuP.ItemIndicator>
      </span>
      {children}
    </MenuP.CheckboxItem>
  );
}
export const MenuLabel = ({ className, ...props }: React.ComponentProps<typeof MenuP.Label>) => (
  <MenuP.Label className={cn("px-2 py-1.5 text-xs font-medium text-muted-foreground", className)} {...props} />
);
export const MenuSeparator = () => <MenuP.Separator className="my-1 h-px bg-border" />;
