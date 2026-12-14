"use client";

import { CalendarClock, X } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Field, Input, SearchInput, Select, type Option } from "@/components/ui/form";
import { Popover } from "@/components/ui/overlay";
import { useDebounced, RANGES, useTimeRange, type UrlState } from "@/lib/hooks";
import { cn } from "@/lib/utils";

export function FilterBar({ children, url, keys, className }: { children: ReactNode; url?: UrlState; keys?: string[]; className?: string }) {
  const active = url && keys ? url.active(keys) : 0;
  return (
    <div className={cn("flex flex-wrap items-center gap-2", className)} role="search">
      {children}
      {active > 0 && <Button variant="ghost" size="sm" onClick={() => url!.set(Object.fromEntries(keys!.map((k) => [k, null])))}><X />Clear {active === 1 ? "filter" : `${active} filters`}</Button>}
    </div>
  );
}

export function FilterSelect({ url, name, all, options, className }: { url: UrlState; name: string; all: string; options: Option[]; className?: string }) {
  const value = url.get(name);
  return <Select aria-label={all} value={value} clearable={all} options={options} onChange={(v) => url.set({ [name]: v })} className={cn("w-auto min-w-36 max-w-60", value && "border-accent/50 bg-accent/[0.06]", className)} />;
}

export function FilterText({ url, name, placeholder, className }: { url: UrlState; name: string; placeholder: string; className?: string }) {
  const stored = url.get(name) ?? "";
  const [text, setText] = useState(stored);
  const [seen, setSeen] = useState(stored);
  const settled = useDebounced(text);
  // The address can change from outside, for example when all filters are cleared.
  if (seen !== stored) {
    setSeen(stored);
    if (stored !== text.trim()) setText(stored);
  }
  useEffect(() => {
    if (settled === text && settled.trim() !== stored) url.set({ [name]: settled.trim() });
    // Only a settled text writes to the address.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settled]);
  return <SearchInput aria-label={placeholder} placeholder={placeholder} value={text} onChange={setText} className={cn("w-56", className)} />;
}

const toLocal = (iso?: string) => (iso ? new Date(iso).toISOString().slice(0, 16) : "");
const toIso = (local: string) => (local ? new Date(`${local}:00Z`).toISOString() : "");

export function TimeRange({ url }: { url: UrlState }) {
  const range = useTimeRange(url);
  const [open, setOpen] = useState(false);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const invalid = Boolean(from && to && from >= to);
  const choose = (value: string | null) => { url.set({ range: value, from: null, to: null }); setOpen(false); };
  return (
    <Popover open={open} onOpenChange={(o) => { setOpen(o); if (o) { setFrom(toLocal(range.time_from)); setTo(toLocal(range.time_to)); } }}
      trigger={<Button aria-label={`Time range: ${range.label}`} className={cn(range.label !== "All time" && "border-accent/50 bg-accent/[0.06]")}><CalendarClock />{range.label}</Button>}>
      <div className="grid grid-cols-2 gap-1.5">
        <Button size="sm" variant={range.label === "All time" ? "primary" : "secondary"} onClick={() => choose(null)}>All time</Button>
        {RANGES.map((r) => <Button key={r.value} size="sm" variant={url.get("range") === r.value ? "primary" : "secondary"} onClick={() => choose(r.value)}>{r.label}</Button>)}
      </div>
      <form className="mt-4 space-y-3 border-t pt-4" onSubmit={(e) => { e.preventDefault(); if (!invalid) { url.set({ range: null, from: toIso(from), to: toIso(to) }); setOpen(false); } }}>
        <Field label="From (UTC)">{(p) => <Input {...p} type="datetime-local" value={from} onChange={(e) => setFrom(e.target.value)} />}</Field>
        <Field label="To (UTC)" error={invalid ? "The end must be after the start." : undefined}>{(p) => <Input {...p} type="datetime-local" value={to} onChange={(e) => setTo(e.target.value)} />}</Field>
        <Button type="submit" variant="primary" className="w-full" disabled={invalid || (!from && !to)}>Apply range</Button>
      </form>
      <p className="mt-3 text-xs text-dim">Time of the traffic, not of the upload.</p>
    </Popover>
  );
}
