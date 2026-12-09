"use client";

import {
  Avatar as AvatarP,
  Checkbox as CheckboxP,
  Popover as PopoverP,
  Separator as SeparatorP,
  Slider as SliderP,
  Switch as SwitchP,
  Tabs as TabsP,
  Tooltip as TooltipP,
} from "radix-ui";
import { Check } from "lucide-react";
import { cn, initials } from "@/lib/utils";

/* ---------------- Card ---------------- */
export function Card({ className, ...props }: React.ComponentProps<"div">) {
  return <div className={cn("rounded-[var(--radius-card)] border border-border bg-card shadow-sm", className)} {...props} />;
}
export function CardHeader({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("flex items-start justify-between gap-3 px-4 pt-4 pb-2", className)} {...props} />;
}
export function CardTitle({ className, ...props }: React.HTMLAttributes<HTMLHeadingElement>) {
  return <h2 className={cn("text-md font-semibold tracking-tight", className)} {...props} />;
}
export function CardDescription({ className, ...props }: React.HTMLAttributes<HTMLParagraphElement>) {
  return <p className={cn("text-sm text-muted-foreground", className)} {...props} />;
}
export function CardContent({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("px-4 pb-4", className)} {...props} />;
}

/* ---------------- Badge ---------------- */
const BADGE = {
  neutral: "bg-muted text-muted-foreground",
  primary: "bg-primary-soft text-primary-text",
  success: "bg-success-soft text-success-text",
  warning: "bg-warning-soft text-warning-text",
  danger: "bg-danger-soft text-danger-text",
  info: "bg-info-soft text-info-text",
  accent: "bg-accent-soft text-warning-text",
  outline: "border border-border text-muted-foreground",
} as const;
export type BadgeTone = keyof typeof BADGE;
export function Badge({ tone = "neutral", className, ...props }: React.HTMLAttributes<HTMLSpanElement> & { tone?: BadgeTone }) {
  return (
    <span
      className={cn("inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-xs font-medium whitespace-nowrap [&_svg]:size-3", BADGE[tone], className)}
      {...props}
    />
  );
}

/* ---------------- Skeleton ---------------- */
export function Skeleton({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("animate-pulse rounded-md bg-muted", className)} aria-hidden {...props} />;
}

/* ---------------- Separator ---------------- */
export function Separator({ className, orientation = "horizontal" }: { className?: string; orientation?: "horizontal" | "vertical" }) {
  return (
    <SeparatorP.Root
      orientation={orientation}
      className={cn("shrink-0 bg-border", orientation === "horizontal" ? "h-px w-full" : "h-full w-px", className)}
    />
  );
}

/* ---------------- Tabs ---------------- */
export const Tabs = TabsP.Root;
export function TabsList({ className, ...props }: React.ComponentProps<typeof TabsP.List>) {
  return (
    <TabsP.List
      className={cn("inline-flex items-center gap-1 overflow-x-auto border-b border-border w-full", className)}
      {...props}
    />
  );
}
export function TabsTrigger({ className, ...props }: React.ComponentProps<typeof TabsP.Trigger>) {
  return (
    <TabsP.Trigger
      className={cn(
        "relative -mb-px inline-flex h-9 items-center gap-1.5 whitespace-nowrap border-b-2 border-transparent px-3 text-sm font-medium text-muted-foreground transition-colors hover:text-foreground data-[state=active]:border-primary data-[state=active]:text-foreground cursor-pointer [&_svg]:size-4",
        className,
      )}
      {...props}
    />
  );
}
export function TabsContent({ className, ...props }: React.ComponentProps<typeof TabsP.Content>) {
  return <TabsP.Content className={cn("pt-4 focus-visible:outline-none", className)} {...props} />;
}

/* ---------------- Segmented control ---------------- */
export function Segmented<T extends string>({
  value,
  onChange,
  options,
  label,
  className,
}: {
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: React.ReactNode; icon?: React.ReactNode }[];
  label: string;
  className?: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className={cn("inline-flex rounded-[var(--radius-input)] border border-input bg-muted p-0.5", className)}>
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          onClick={() => onChange(o.value)}
          className={cn(
            "inline-flex h-7 items-center gap-1.5 rounded-md px-2.5 text-sm font-medium text-muted-foreground transition-colors cursor-pointer [&_svg]:size-4",
            value === o.value && "bg-card text-foreground shadow-sm",
          )}
        >
          {o.icon}
          {o.label}
        </button>
      ))}
    </div>
  );
}

/* ---------------- Switch / Checkbox / Slider ---------------- */
export function Switch({ className, ...props }: React.ComponentProps<typeof SwitchP.Root>) {
  return (
    <SwitchP.Root
      className={cn(
        "peer inline-flex h-5 w-9 shrink-0 cursor-pointer items-center rounded-full border-2 border-transparent bg-input transition-colors data-[state=checked]:bg-primary disabled:opacity-50",
        className,
      )}
      {...props}
    >
      <SwitchP.Thumb className="pointer-events-none block size-4 rounded-full bg-white shadow transition-transform data-[state=checked]:translate-x-4" />
    </SwitchP.Root>
  );
}

export function Checkbox({ className, ...props }: React.ComponentProps<typeof CheckboxP.Root>) {
  return (
    <CheckboxP.Root
      className={cn(
        "peer size-4 shrink-0 cursor-pointer rounded border border-input bg-card data-[state=checked]:border-primary data-[state=checked]:bg-primary data-[state=checked]:text-white",
        className,
      )}
      {...props}
    >
      <CheckboxP.Indicator className="flex items-center justify-center">
        <Check className="size-3" strokeWidth={3} />
      </CheckboxP.Indicator>
    </CheckboxP.Root>
  );
}

export function Slider({ className, label, ...props }: React.ComponentProps<typeof SliderP.Root> & { label: string }) {
  const count = (props.value ?? props.defaultValue ?? [0]).length;
  return (
    <SliderP.Root className={cn("relative flex h-5 w-full touch-none items-center select-none", className)} {...props}>
      <SliderP.Track className="relative h-1.5 grow overflow-hidden rounded-full bg-muted">
        <SliderP.Range className="absolute h-full bg-primary" />
      </SliderP.Track>
      {Array.from({ length: count }).map((_, i) => (
        <SliderP.Thumb
          key={i}
          aria-label={count > 1 ? `${label} ${i === 0 ? "minimum" : "maximum"}` : label}
          className="block size-4 cursor-grab rounded-full border-2 border-primary bg-card shadow focus-visible:outline-2 focus-visible:outline-ring"
        />
      ))}
    </SliderP.Root>
  );
}

/* ---------------- Tooltip ---------------- */
export function Tooltip({ content, children, side = "top" }: { content: React.ReactNode; children: React.ReactNode; side?: "top" | "bottom" | "left" | "right" }) {
  return (
    <TooltipP.Root>
      <TooltipP.Trigger asChild>{children}</TooltipP.Trigger>
      <TooltipP.Portal>
        <TooltipP.Content
          side={side}
          sideOffset={6}
          className="z-50 max-w-xs rounded-md bg-foreground px-2 py-1 text-xs text-background shadow-md animate-in"
        >
          {content}
        </TooltipP.Content>
      </TooltipP.Portal>
    </TooltipP.Root>
  );
}

/* ---------------- Popover ---------------- */
export const Popover = PopoverP.Root;
export const PopoverTrigger = PopoverP.Trigger;
export function PopoverContent({ className, align = "start", ...props }: React.ComponentProps<typeof PopoverP.Content>) {
  return (
    <PopoverP.Portal>
      <PopoverP.Content
        align={align}
        sideOffset={6}
        className={cn("z-50 w-72 rounded-[var(--radius-card)] border border-border bg-card p-3 shadow-lg animate-in outline-none", className)}
        {...props}
      />
    </PopoverP.Portal>
  );
}

/* ---------------- Avatar ---------------- */
export function Avatar({ name, src, className }: { name?: string | null; src?: string | null; className?: string }) {
  return (
    <AvatarP.Root className={cn("inline-flex size-7 shrink-0 items-center justify-center overflow-hidden rounded-full bg-primary-soft text-xs font-semibold text-primary-text", className)}>
      {src && <AvatarP.Image src={src} alt="" className="size-full object-cover" />}
      <AvatarP.Fallback title={name ?? undefined}>{initials(name)}</AvatarP.Fallback>
    </AvatarP.Root>
  );
}

/* ---------------- Kbd ---------------- */
export function Kbd({ children, className }: { children: React.ReactNode; className?: string }) {
  return (
    <kbd className={cn("inline-flex h-5 min-w-5 items-center justify-center rounded border border-border bg-muted px-1 font-mono text-[11px] text-muted-foreground", className)}>
      {children}
    </kbd>
  );
}
