"use client";

import { Check, CircleAlert, Copy, Info, PlugZap, RotateCw, SearchX, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { Progress as RProgress, Tabs as RTabs } from "radix-ui";
import { useState, type ReactNode } from "react";

import { ApiError, OFFLINE, problems } from "@/lib/api";
import { cn } from "@/lib/utils";

import { Button } from "./button";
import { Tip } from "./overlay";

interface PanelProps {
  title?: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  children?: ReactNode;
  className?: string;
  bodyClassName?: string;
  /** Tables reach the edges of their panel. */
  flush?: boolean;
  id?: string;
}

export function Panel({ title, description, actions, children, className, bodyClassName, flush, id }: PanelProps) {
  return (
    <section id={id} className={cn("flex min-w-0 flex-col rounded-lg border bg-card", className)}>
      {(title || actions) && (
        <header className="flex min-h-11 flex-wrap items-center justify-between gap-x-4 gap-y-1.5 border-b px-4 py-2">
          <div className="min-w-0">
            {title && <h2 className="text-sm font-semibold text-ink">{title}</h2>}
            {description && <p className="text-xs text-dim">{description}</p>}
          </div>
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={cn("min-w-0 flex-1", !flush && "p-4", bodyClassName)}>{children}</div>
    </section>
  );
}

export function PageHeader({ title, description, actions, meta }: { title: ReactNode; description?: ReactNode; actions?: ReactNode; meta?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
      <div className="min-w-0 max-w-3xl">
        <h1 className="break-words text-xl font-semibold tracking-tight text-ink">{title}</h1>
        {description && <p className="mt-1 text-sm text-dim">{description}</p>}
        {meta && <div className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-dim">{meta}</div>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Metric({ label, value, note, href, tone, title }: { label: ReactNode; value: ReactNode; note?: ReactNode; href?: string; tone?: string; title?: string }) {
  const body = (
    <>
      <p className="flex items-center gap-1.5 text-xs text-dim">
        {tone && <span className="size-1.5 rounded-full" style={{ background: tone }} aria-hidden />}
        {label}
      </p>
      <p className="mt-1 truncate text-[1.375rem] font-semibold leading-7 tracking-tight text-ink" title={title}>{value}</p>
      {note && <p className="mt-0.5 text-xs text-dim">{note}</p>}
    </>
  );
  const box = "block min-w-0 bg-card px-4 py-3";
  return href ? <Link href={href} className={cn(box, "transition-colors hover:bg-raised")}>{body}</Link> : <div className={box}>{body}</div>;
}

/** Metrics share one frame, separated by hairlines instead of separate boxes. */
export function MetricRow({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("grid grid-cols-2 gap-px overflow-hidden rounded-lg border bg-line sm:grid-cols-3 xl:grid-cols-6", className)}>{children}</div>;
}

export interface Fact {
  label: ReactNode;
  value: ReactNode;
  mono?: boolean;
}

export function Facts({ items, columns = 1 }: { items: (Fact | false | null | undefined)[]; columns?: 1 | 2 | 3 | 4 }) {
  const grid = { 1: "", 2: "sm:grid-cols-2", 3: "sm:grid-cols-2 xl:grid-cols-3", 4: "sm:grid-cols-2 xl:grid-cols-4" }[columns];
  return (
    <dl className={cn("grid gap-x-8", grid)}>
      {items.filter((i): i is Fact => Boolean(i)).map((f, i) => (
        <div key={i} className="flex items-baseline justify-between gap-4 border-b border-line/70 py-1.5 last:border-b-0">
          <dt className="shrink-0 text-xs text-dim">{f.label}</dt>
          <dd className={cn("min-w-0 break-words text-right text-sm text-ink num", f.mono && "font-mono text-xs")}>{f.value}</dd>
        </div>
      ))}
    </dl>
  );
}

const TONES = {
  neutral: "border-line-strong bg-raised text-soft",
  accent: "border-accent/35 bg-accent/10 text-[#86dcec]",
  blue: "border-blue/40 bg-blue/12 text-[#9dbfff]",
  good: "border-good/35 bg-good/10 text-[#7fd6b6]",
  warn: "border-medium/35 bg-medium/10 text-[#f0d27e]",
  bad: "border-critical/40 bg-critical/10 text-[#ff93a6]",
} as const;
export type Tone = keyof typeof TONES;

export function Badge({ tone = "neutral", children, className, title }: { tone?: Tone; children: ReactNode; className?: string; title?: string }) {
  return <span title={title} className={cn("inline-flex h-5 max-w-full items-center gap-1 whitespace-nowrap rounded-sm border px-1.5 text-2xs font-medium", TONES[tone], className)}>{children}</span>;
}

const NOTICE = { info: [Info, "border-line-strong bg-raised/60 [&>svg]:text-accent"], warn: [TriangleAlert, "border-medium/30 bg-medium/[0.06] [&>svg]:text-medium"], error: [CircleAlert, "border-critical/35 bg-critical/[0.07] [&>svg]:text-critical"] } as const;

export function Notice({ kind = "info", title, children, className }: { kind?: keyof typeof NOTICE; title?: ReactNode; children?: ReactNode; className?: string }) {
  const [Icon, style] = NOTICE[kind];
  return (
    <div role={kind === "error" ? "alert" : "note"} className={cn("flex gap-2.5 rounded-md border px-3 py-2.5 text-sm text-soft", style, className)}>
      <Icon className="mt-0.5 size-3.5 shrink-0" aria-hidden />
      <div className="min-w-0 space-y-1">
        {title && <p className="font-medium text-ink">{title}</p>}
        {children && <div className="[&_a]:text-accent [&_a]:underline [&_a]:underline-offset-2">{children}</div>}
      </div>
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-sheen rounded bg-raised", className)} aria-hidden />;
}

export function Loading({ rows = 4, className }: { rows?: number; className?: string }) {
  return (
    <div role="status" aria-label="Loading" className={cn("space-y-2.5", className)}>
      {Array.from({ length: rows }, (_, i) => <Skeleton key={i} className={cn("h-5", i % 3 === 2 ? "w-2/3" : i % 3 === 1 ? "w-11/12" : "w-full")} />)}
    </div>
  );
}

export function Empty({ title, children, action, icon, className }: { title: ReactNode; children?: ReactNode; action?: ReactNode; icon?: ReactNode; className?: string }) {
  return (
    <div className={cn("flex flex-col items-center justify-center gap-1.5 px-6 py-10 text-center", className)}>
      <span className="mb-1.5 flex size-9 items-center justify-center rounded-md border border-line-strong bg-raised text-dim [&_svg]:size-4" aria-hidden>{icon ?? <SearchX />}</span>
      <p className="text-sm font-medium text-ink">{title}</p>
      {children && <div className="max-w-md text-sm text-dim">{children}</div>}
      {action && <div className="mt-3 flex flex-wrap justify-center gap-2">{action}</div>}
    </div>
  );
}

export function Failure({ error, retry, className }: { error: ApiError; retry?: () => void; className?: string }) {
  const offline = error.code === OFFLINE;
  const details = problems(error);
  return (
    <div role="alert" className={cn("flex flex-col items-center justify-center gap-1.5 px-6 py-10 text-center", className)}>
      <span className="mb-1.5 flex size-9 items-center justify-center rounded-md border border-critical/40 bg-critical/10 text-critical" aria-hidden>{offline ? <PlugZap className="size-4" /> : <CircleAlert className="size-4" />}</span>
      <p className="text-sm font-medium text-ink">{offline ? "The analysis server does not answer" : error.message}</p>
      {offline && <p className="max-w-md text-sm text-dim">{error.message} Start it with <code className="font-mono text-xs text-soft">scripts\start.ps1</code> and try again.</p>}
      {details.length > 0 && <ul className="max-w-lg text-left text-xs text-dim">{details.map((d) => <li key={d}>{d}</li>)}</ul>}
      {error.requestId && <p className="font-mono text-2xs text-dim">Request {error.requestId}</p>}
      {retry && <Button size="sm" className="mt-3" onClick={retry}><RotateCw />Try again</Button>}
    </div>
  );
}

interface QueryLike<T> {
  data: T | undefined;
  error: ApiError | null;
  isPending: boolean;
  refetch: () => unknown;
}

/** Loading, error and content of one request in one place. */
export function Query<T>({ query, children, rows, className }: { query: QueryLike<T>; children: (data: T) => ReactNode; rows?: number; className?: string }) {
  if (query.data !== undefined) return <>{children(query.data)}</>;
  if (query.error) return <Failure error={query.error} retry={() => query.refetch()} className={className} />;
  return <Loading rows={rows} className={cn("p-4", className)} />;
}

export function Progress({ value, label, className }: { value: number | null | undefined; label: string; className?: string }) {
  return (
    <RProgress.Root value={value ?? null} aria-label={label} className={cn("h-1 w-full overflow-hidden rounded-full bg-line-strong", className)}>
      <RProgress.Indicator className={cn("h-full rounded-full bg-accent transition-[width] duration-300", value == null && "w-1/3 animate-sheen")} style={value == null ? undefined : { width: `${Math.min(100, Math.max(0, value))}%` }} />
    </RProgress.Root>
  );
}

export interface TabItem {
  value: string;
  label: ReactNode;
  count?: number | null;
  content: ReactNode;
  hidden?: boolean;
}

export function Tabs({ items, value, onChange, className, actions }: { items: TabItem[]; value: string; onChange: (v: string) => void; className?: string; actions?: ReactNode }) {
  const shown = items.filter((i) => !i.hidden);
  const active = shown.some((i) => i.value === value) ? value : shown[0]?.value;
  return (
    <RTabs.Root value={active} onValueChange={onChange} className={cn("min-w-0", className)}>
      <div className="flex items-end justify-between gap-4 border-b">
        <RTabs.List className="-mb-px flex min-w-0 gap-5 overflow-x-auto [scrollbar-width:none]">
          {shown.map((t) => (
            <RTabs.Trigger key={t.value} value={t.value} className="flex shrink-0 items-center gap-1.5 border-b-2 border-transparent px-0.5 pb-2.5 pt-1 text-sm text-dim transition-colors hover:text-ink focus-visible:outline-offset-[-2px] data-[state=active]:border-accent data-[state=active]:text-ink">
              {t.label}
              {t.count != null && <span className="rounded-sm bg-raised px-1 text-2xs text-dim num">{t.count.toLocaleString("en-GB")}</span>}
            </RTabs.Trigger>
          ))}
        </RTabs.List>
        {actions && <div className="flex shrink-0 gap-2 pb-2">{actions}</div>}
      </div>
      {shown.map((t) => <RTabs.Content key={t.value} value={t.value} className="pt-4 focus-visible:outline-none">{t.content}</RTabs.Content>)}
    </RTabs.Root>
  );
}

export function Segmented<T extends string>({ value, onChange, options, label }: { value: T; onChange: (v: T) => void; options: { value: T; label: ReactNode }[]; label: string }) {
  return (
    <div role="group" aria-label={label} className="inline-flex h-8 rounded-md border border-line-strong bg-base p-0.5">
      {options.map((o) => (
        <button key={o.value} type="button" aria-pressed={value === o.value} onClick={() => onChange(o.value)} className="rounded-sm px-2.5 text-xs font-medium text-dim transition-colors hover:text-ink aria-pressed:bg-raised aria-pressed:text-ink aria-pressed:shadow-[inset_0_0_0_1px_var(--color-line-strong)]">
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function CopyText({ text, children, className }: { text: string; children?: ReactNode; className?: string }) {
  const [done, setDone] = useState(false);
  const copy = async () => {
    await navigator.clipboard.writeText(text);
    setDone(true);
    setTimeout(() => setDone(false), 1400);
  };
  return (
    <Tip text={done ? "Copied" : text}>
      <button type="button" onClick={copy} aria-label={`Copy ${text}`} className={cn("group inline-flex max-w-full items-center gap-1 font-mono text-xs text-soft hover:text-ink", className)}>
        <span className="truncate">{children ?? text}</span>
        {done ? <Check className="size-3 shrink-0 text-good" /> : <Copy className="size-3 shrink-0 opacity-45 group-hover:opacity-100" />}
      </button>
    </Tip>
  );
}

/** A thin bar for a share inside a table cell or list. */
export function ShareBar({ share, color = "var(--color-accent)", className }: { share: number; color?: string; className?: string }) {
  return <span className={cn("block h-1.5 w-full overflow-hidden rounded-full bg-raised", className)} aria-hidden><span className="block h-full rounded-full" style={{ width: `${Math.max(share * 100, share > 0 ? 1.5 : 0)}%`, background: color }} /></span>;
}
