"use client";

import { ChevronsDown, ChevronsUp, Equal, Minus, TriangleAlert } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { Badge, type Tone } from "@/components/ui/display";
import { Tip } from "@/components/ui/overlay";
import { classColor, ORIGINS, SEVERITY_COLOR, SOURCES } from "@/lib/domain";
import { endpoint, humanise, percent, time } from "@/lib/format";
import { cn } from "@/lib/utils";

const SEVERITY_ICON = { critical: TriangleAlert, high: ChevronsUp, medium: Equal, low: ChevronsDown, info: Minus } as const;

/** Shape, word and colour together, so severity never depends on colour alone. */
export function SeverityTag({ severity, className }: { severity: string; className?: string }) {
  const Icon = SEVERITY_ICON[severity as keyof typeof SEVERITY_ICON] ?? Minus;
  const color = SEVERITY_COLOR[severity] ?? SEVERITY_COLOR.info;
  return (
    <span className={cn("inline-flex h-5 items-center gap-1 whitespace-nowrap rounded-sm border px-1.5 text-2xs font-medium text-ink", className)} style={{ borderColor: `${color}59`, background: `${color}1c` }}>
      <Icon className="size-3" style={{ color }} strokeWidth={2.5} aria-hidden />
      {humanise(severity)}
    </span>
  );
}

const STATUS_TONE: Record<string, Tone> = {
  new: "accent", acknowledged: "blue", investigating: "warn", resolved: "good", false_positive: "neutral",
  open: "accent", in_progress: "warn", contained: "blue", closed: "neutral",
  pending: "neutral", processing: "accent", running: "accent", ready: "good", completed: "good", failed: "bad", cancelled: "neutral", stopped: "neutral", interrupted: "warn",
  draft: "neutral", enabled: "good", disabled: "warn", archived: "neutral",
  active: "good", registered: "blue", unregistered: "neutral", candidate: "neutral", retired: "neutral", inactive: "neutral",
};

export function StatusTag({ status, className }: { status: string; className?: string }) {
  const live = status === "running" || status === "processing";
  return (
    <Badge tone={STATUS_TONE[status] ?? "neutral"} className={className}>
      {live && <span className="size-1.5 animate-sheen rounded-full bg-accent" aria-hidden />}
      {humanise(status)}
    </Badge>
  );
}

export function SourceTag({ source }: { source: string }) {
  const s = SOURCES[source];
  return (
    <Tip text={s?.hint}>
      <span className="inline-flex items-center gap-1.5 whitespace-nowrap text-sm text-soft">
        <span className="size-2 rounded-[2px]" style={{ background: s?.color ?? "#8494a0" }} aria-hidden />
        {s?.label ?? humanise(source)}
      </span>
    </Tip>
  );
}

export function OriginTag({ origin }: { origin: string }) {
  const o = ORIGINS[origin];
  return <Badge tone={o?.tone}>{o?.label ?? humanise(origin)}</Badge>;
}

export function ClassTag({ name, confidence }: { name: string | null | undefined; confidence?: number | null }) {
  if (!name) return <span className="text-dim">Not scored</span>;
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap text-sm text-ink">
      <span className="size-2 rounded-[2px]" style={{ background: classColor(name) }} aria-hidden />
      {name}
      {confidence != null && <span className="text-xs text-dim num" title="Confidence of the model, not the probability of an attack">{percent(confidence, 0)}</span>}
    </span>
  );
}

export function Address({ ip, port, link = true }: { ip: string | null | undefined; port?: number | null; link?: boolean }) {
  if (!ip) return <span className="text-dim">Not available</span>;
  const text = <span className="font-mono text-xs">{endpoint(ip, port)}</span>;
  return link ? <Link href={`/assets?address=${encodeURIComponent(ip)}`} onClick={(e) => e.stopPropagation()} className="text-soft underline-offset-2 hover:text-accent hover:underline">{text}</Link> : text;
}

export function Path({ src, sport, dst, dport }: { src: string | null | undefined; sport?: number | null; dst: string | null | undefined; dport?: number | null }) {
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      <Address ip={src} port={sport} link={false} />
      <span className="text-dim" aria-label="to">→</span>
      <Address ip={dst} port={dport} link={false} />
    </span>
  );
}

export function Time({ at, className }: { at: string | null | undefined; className?: string }) {
  return <time dateTime={at ?? undefined} className={cn("whitespace-nowrap num", className)} title={at ? `${time(at)} UTC` : undefined}>{time(at)}</time>;
}

export function TextLink({ href, children, className }: { href: string; children: ReactNode; className?: string }) {
  return <Link href={href} className={cn("text-accent underline-offset-2 hover:underline", className)} onClick={(e) => e.stopPropagation()}>{children}</Link>;
}
