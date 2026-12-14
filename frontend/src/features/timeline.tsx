"use client";

import Link from "next/link";

import { Pager } from "@/components/data-table";
import { OriginTag, SeverityTag } from "@/components/domain";
import { FilterBar, FilterSelect, FilterText, TimeRange } from "@/components/filters";
import { wholeAddress } from "@/components/links";
import { Badge, Empty, Failure, Loading, PageHeader, Panel } from "@/components/ui/display";
import { CheckField } from "@/components/ui/form";
import { useGet, type Page } from "@/lib/api";
import { optionsOf, SEVERITIES } from "@/lib/domain";
import { humanise, time } from "@/lib/format";
import { useTimeRange, useUrlState } from "@/lib/hooks";
import type { TimelineEntry } from "@/lib/shapes";

import { useNames } from "./file-analysis";

const CATEGORIES: Record<string, { label: string; color: string }> = {
  model_detection: { label: "Classifier detection", color: "#2fa3c7" }, anomaly_observation: { label: "Unusual traffic", color: "#d28e05" }, flow_rule_match: { label: "Flow rule match", color: "#9887ef" }, window_rule_match: { label: "Window rule match", color: "#0aac23" },
  behaviour_observation: { label: "Behaviour check", color: "#e24d8b" }, traffic_statistic: { label: "Traffic statistic", color: "#338ced" }, alert_created: { label: "Alert created", color: "#f5853f" }, alert_activity: { label: "Alert changed", color: "#8494a0" },
  rule_activity: { label: "Rule changed", color: "#8494a0" }, investigation_activity: { label: "Investigation", color: "#8494a0" }, incident_activity: { label: "Incident", color: "#8494a0" }, retention_activity: { label: "Retention", color: "#8494a0" },
};
const KEYS = ["category", "severity", "address", "capture", "range", "from", "to", "replays"];

function hrefOf(e: TimelineEntry) {
  if (e.alert_id) return `/alerts/${e.alert_id}`;
  if (e.detection_id) return `/detections/${e.detection_id}`;
  if (e.case_id) return `/${e.category === "incident_activity" || e.case_reference?.startsWith("INC") ? "incidents" : "investigations"}/${e.case_id}`;
  if (e.category === "rule_activity") return "/rules";
  return e.category === "retention_activity" ? "/retention" : undefined;
}

/** Network events at their traffic time and analyst work at the time it was done, in one order. */
export function TimelineList({ caseId }: { caseId?: string }) {
  const url = useUrlState();
  const range = useTimeRange(url);
  const names = useNames();
  const address = wholeAddress(url.get("address"));
  const category = url.get("category");
  const order = url.get("order") === "asc" ? "asc" : "desc";
  const q = useGet<"/api/v1/timeline", Page<TimelineEntry>>("/api/v1/timeline", { params: { query: {
    page: url.int("page", 1), page_size: 50, order, category: category ? [category as "alert_created"] : undefined, minimum_severity: url.get("severity") as "low" | undefined, address: address.value, capture_id: url.get("capture"), session_id: url.get("session"), case_id: caseId,
    time_from: range.time_from, time_to: range.time_to, include_replays: url.flag("replays") || undefined } } });
  const days = new Map<string, TimelineEntry[]>();
  for (const e of q.data?.items ?? []) { const day = time(e.occurred_at).slice(0, 11); days.set(day, [...(days.get(day) ?? []), e]); }
  return (
    <Panel title={caseId ? "What happened in this case" : "Events"} flush actions={<FilterBar url={url} keys={KEYS}>
      <FilterText url={url} name="address" placeholder="Host address" className="w-40" /><FilterSelect url={url} name="category" all="All events" options={optionsOf(Object.keys(CATEGORIES), (c) => CATEGORIES[c].label)} />
      <FilterSelect url={url} name="severity" all="Any severity" options={optionsOf(SEVERITIES, (s) => `${humanise(s)} and above`)} />{!caseId && <FilterSelect url={url} name="capture" all="All captures" options={names.captures.map((c) => ({ value: c.id, label: c.name }))} />}<TimeRange url={url} />
      <FilterSelect url={url} name="order" all="Newest first" options={[{ value: "asc", label: "Oldest first" }]} className="min-w-32" />{!caseId && <CheckField label="Replays" checked={url.flag("replays")} onCheckedChange={(v) => url.set({ replays: v === true })} />}
    </FilterBar>}>
      {address.incomplete && <p className="border-b px-4 py-2 text-xs text-dim">Type the whole address, for example 10.0.0.5. The list is not filtered by address yet.</p>}
      {q.error && !q.data ? <Failure error={q.error} retry={() => q.refetch()} /> : !q.data ? <Loading rows={10} className="p-4" /> : q.data.items.length === 0 ? <Empty title="No event matches" /> : (
        <div className={q.isPlaceholderData ? "opacity-60 transition-opacity" : "transition-opacity"}>
          {[...days].map(([day, entries]) => (
            <section key={day}>
              <h3 className="border-b bg-base/60 px-4 py-1.5 text-xs font-medium text-dim">{day}</h3>
              <ol>
                {entries.map((e, i) => {
                  const c = CATEGORIES[e.category];
                  const href = hrefOf(e);
                  const body = (
                    <>
                      <span className="w-16 shrink-0 pt-0.5 text-xs text-dim num">{time(e.occurred_at).slice(12)}</span>
                      <span className="relative flex w-3 shrink-0 justify-center self-stretch"><span className="absolute inset-y-0 w-px bg-line-strong" /><span className="relative mt-1.5 size-2.5 rounded-full border-2 border-card" style={{ background: c?.color }} /></span>
                      <span className="min-w-0 flex-1 py-0.5"><span className="block truncate text-sm text-ink">{e.title}</span><span className="text-xs text-dim">{c?.label ?? humanise(e.category)}{e.case_reference && `, ${e.case_reference}`}</span></span>
                      <span className="flex shrink-0 items-center gap-2 pt-0.5">{e.origin && e.origin !== "capture" && <OriginTag origin={e.origin} />}{e.time_meaning !== "network traffic" && <Badge title="Time of the analyst's work, not of the traffic">Recorded</Badge>}{e.severity && <SeverityTag severity={e.severity} />}</span>
                    </>
                  );
                  const row = "flex items-start gap-3 px-4 py-1.5";
                  return <li key={`${e.category}${e.record_id}${e.action}${i}`}>{href ? <Link href={href} className={`${row} hover:bg-raised/70 focus-visible:bg-raised`}>{body}</Link> : <div className={row}>{body}</div>}</li>;
                })}
              </ol>
            </section>
          ))}
          <Pager page={q.data.page} pages={q.data.pages} total={q.data.total} size={q.data.page_size} noun="events" onPage={(page) => url.set({ page })} />
        </div>
      )}
    </Panel>
  );
}

export function TimelinePage() {
  return (
    <>
      <PageHeader title="Threat Timeline" description="Detections and alerts at the time of the traffic, and analyst work at the time it was done. Order in time does not prove that one event caused another." />
      <TimelineList />
    </>
  );
}
