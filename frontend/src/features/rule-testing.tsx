"use client";

import { Play, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { PagedTable, Table } from "@/components/data-table";
import { StatusTag, Time } from "@/components/domain";
import { Button } from "@/components/ui/button";
import { Badge, Empty, Notice, PageHeader, Panel, Query } from "@/components/ui/display";
import { Checkbox, Field, Input, Select } from "@/components/ui/form";
import { api, unwrap, useAction, useGet } from "@/lib/api";
import { count, humanise, number, percent, seconds, time } from "@/lib/format";
import { usePaging, useUrlState } from "@/lib/hooks";
import type { RuleDefinition } from "@/lib/shapes";

import { DefinitionText, OPERATOR_SIGN } from "./conditions";
import { useNames } from "./file-analysis";
import { KIND_TEXT } from "./rules";

export interface CandidateDraft { rule: string; version: string; thresholds: string }
export const newCandidate = (): CandidateDraft => ({ rule: "", version: "", thresholds: "" });

/** Rules, versions or thresholds to evaluate side by side. */
export function CandidatePicker({ value, onChange, flowOnly }: { value: CandidateDraft[]; onChange: (v: CandidateDraft[]) => void; flowOnly?: boolean }) {
  const rules = useGet("/api/v1/rules", { params: { query: { page_size: 100, sort: "name", order: "asc" } } });
  const usable = rules.data?.items.filter((r) => !flowOnly || r.kind === "flow") ?? [];
  const set = (i: number, part: Partial<CandidateDraft>) => onChange(value.map((c, j) => (j === i ? { ...c, ...part } : c)));
  if (rules.data && usable.length === 0) return <Notice title={flowOnly ? "No rule for single flows exists" : "No rule exists yet"}><Link href="/rules/new">Create a rule</Link> first. A draft is enough for a test.</Notice>;
  return (
    <div className="space-y-2">
      {value.map((c, i) => {
        const r = usable.find((x) => x.id === c.rule);
        return (
          <div key={i} className="grid gap-2 rounded-md border bg-base p-2 sm:grid-cols-[minmax(0,1.5fr)_8rem_minmax(0,1fr)_auto]">
            <Select aria-label="Rule" value={c.rule} onChange={(rule) => set(i, { rule, version: "", thresholds: "" })} placeholder="Choose a rule" options={usable.map((x) => ({ value: x.id, label: x.name, hint: `${KIND_TEXT(x.kind)}, ${x.status}` }))} />
            <Select aria-label="Version" value={c.version} clearable="Current" disabled={!r} onChange={(version) => set(i, { version })} options={Array.from({ length: r?.current_version ?? 0 }, (_, k) => ({ value: String(k + 1), label: `Version ${k + 1}` }))} />
            {r?.kind === "window" ? <Input aria-label="Thresholds to try" placeholder="Thresholds to try, e.g. 10, 30" value={c.thresholds} onChange={(e) => set(i, { thresholds: e.target.value })} /> : <span className="hidden sm:block" />}
            <Button variant="ghost" size="icon" aria-label="Remove" disabled={value.length === 1} onClick={() => onChange(value.filter((_, j) => j !== i))}><Trash2 /></Button>
          </div>
        );
      })}
      {value.length < 5 && <Button size="sm" variant="ghost" onClick={() => onChange([...value, { ...newCandidate(), rule: value.at(-1)?.rule ?? "" }])}><Plus />Compare with another rule or version</Button>}
    </div>
  );
}

export const candidatesOf = (drafts: CandidateDraft[]) => drafts.filter((c) => c.rule).map((c) => {
  const thresholds = c.thresholds.split(",").map((t) => Number(t.trim())).filter((n) => Number.isFinite(n) && n > 0);
  return { rule_id: c.rule, version: c.version ? Number(c.version) : null, thresholds: thresholds.length ? thresholds : null };
});

/** Stored traffic as a list of check boxes. */
export function TrafficPicker({ captures, sessions, onChange }: { captures: string[]; sessions: string[]; onChange: (captures: string[], sessions: string[]) => void }) {
  const names = useNames();
  const list = useGet("/api/v1/monitoring/sessions", { params: { query: { kind: "live", page_size: 50 } } });
  const ready = names.captures.filter((c) => c.status === "ready");
  const flip = (all: string[], id: string, on: boolean) => (on ? [...all, id] : all.filter((x) => x !== id));
  const row = "flex cursor-pointer items-center gap-2.5 rounded-sm px-2 py-1.5 text-sm hover:bg-raised";
  if (ready.length === 0 && list.data?.items.length === 0) return <Notice title="No stored traffic"><Link href="/captures">Analyse a packet capture</Link> first.</Notice>;
  return (
    <div tabIndex={0} className="max-h-56 space-y-0.5 overflow-y-auto rounded-md border bg-base p-1.5">
      {ready.map((c) => <label key={c.id} className={row}><Checkbox checked={captures.includes(c.id)} onCheckedChange={(on) => onChange(flip(captures, c.id, on === true), sessions)} /><span className="min-w-0 flex-1 truncate">{c.name}</span><span className="text-xs text-dim num">{count(c.flow_count)} flows</span></label>)}
      {list.data?.items.map((s) => <label key={s.id} className={row}><Checkbox checked={sessions.includes(s.id)} onCheckedChange={(on) => onChange(captures, flip(sessions, s.id, on === true))} /><span className="min-w-0 flex-1 truncate">Live on {s.interface}, {time(s.created_at)}</span></label>)}
    </div>
  );
}

interface Example {
  flow_id?: number; started_at?: string; matched_values?: Record<string, unknown>;
  group?: Record<string, string>; window_start?: string; flow_ids?: number[]; measured?: { metric: string; field?: string | null; op: string; value: number; threshold: number }[];
}
interface TestResult { candidate: string; matches: number; flows_involved: number; flows_evaluated: number; undetermined: number; seconds: number; examples: Example[]; examples_shown: number }
export interface Versus { baseline: string; candidate: string; flows_in_both: number; only_baseline: number; only_candidate: number; only_baseline_flow_ids: number[]; only_candidate_flow_ids: number[] }

const FlowLinks = ({ ids, max = 4 }: { ids: number[]; max?: number }) => (ids.length ? <span className="flex flex-wrap gap-x-2">{ids.slice(0, max).map((f) => <Link key={f} href={`/flows/${f}`} className="text-accent hover:underline">{f}</Link>)}{ids.length > max && "…"}</span> : <>–</>);

export function VersusTable({ items, stored = true }: { items: Versus[]; stored?: boolean }) {
  return (
    <Table label="Differences between candidates" rows={items} rowKey={(v) => v.candidate} columns={[
      { key: "a", header: "First", cell: (v) => v.baseline }, { key: "b", header: "Compared with", cell: (v) => <span className="text-ink">{v.candidate}</span> }, { key: "both", header: "In both", align: "right", cell: (v) => count(v.flows_in_both) },
      { key: "oa", header: "Only in the first", align: "right", cell: (v) => count(v.only_baseline) }, { key: "ob", header: "Only in the other", align: "right", cell: (v) => count(v.only_candidate) },
      ...(stored ? [{ key: "ex", header: "Examples of differences", cell: (v: Versus) => <FlowLinks ids={[...v.only_candidate_flow_ids, ...v.only_baseline_flow_ids]} />, from: "lg" as const }] : []),
    ]} />
  );
}

function TestRun({ id }: { id: string }) {
  const q = useGet("/api/v1/rules/tests/{run_id}", { params: { path: { run_id: id } } });
  const [chosen, setChosen] = useState(0);
  return (
    <Query query={q} rows={6}>{(r) => {
      const results = r.executions.map((e) => e.result as unknown as TestResult);
      const x = results[chosen] ?? results[0];
      const comparison = (r.summary as { comparison?: Versus[] }).comparison ?? [];
      const config = (r.configuration as { candidates: { label: string; definition: RuleDefinition }[] }).candidates;
      const tested = config.find((c) => c.label === x?.candidate);
      return (
        <div className="space-y-5">
          <Panel title="Result" description={`${time(r.created_at)} UTC`} flush actions={<Badge tone="blue">Dry run: no alerts</Badge>}>
            <Table label="Results per candidate" rows={results} rowKey={(t) => t.candidate} onRow={(t) => setChosen(results.indexOf(t))} isSelected={(t) => t === x} columns={[
              { key: "c", header: "Candidate", cell: (t) => <span className="font-medium text-ink">{t.candidate}</span> }, { key: "m", header: "Matches", align: "right", cell: (t) => <span className="text-ink">{count(t.matches)}</span> },
              { key: "f", header: "Flows involved", align: "right", cell: (t) => `${count(t.flows_involved)} (${percent(t.flows_evaluated ? t.flows_involved / t.flows_evaluated : 0, 1)})` },
              { key: "e", header: "Flows evaluated", align: "right", cell: (t) => count(t.flows_evaluated), from: "md" }, { key: "u", header: "Undetermined", align: "right", cell: (t) => count(t.undetermined), from: "md" }, { key: "s", header: "Time needed", align: "right", cell: (t) => seconds(t.seconds), from: "lg" },
            ]} />
          </Panel>
          {comparison.length > 0 && <Panel title="Differences" description="By the flows that take part in a match" flush><VersusTable items={comparison} /></Panel>}
          {x && (
            <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-[minmax(0,1fr)_22rem]">
              <Panel title={`Matches of ${x.candidate}`} description={x.examples_shown < x.matches ? `The first ${count(x.examples_shown)} of ${count(x.matches)}` : undefined} flush>
                <div tabIndex={0} className="max-h-[32rem] overflow-y-auto">
                  {tested?.definition.kind === "window" ? (
                    <Table label="Matching windows" rows={x.examples} rowKey={(m) => `${m.window_start}${JSON.stringify(m.group)}`} empty={<Empty title="No window matched" />} columns={[
                      { key: "g", header: "Group", cell: (m) => <span className="text-ink">{Object.entries(m.group ?? {}).map(([k, v]) => <span key={k} className="mr-3 whitespace-nowrap"><span className="text-xs text-dim">{humanise(k)}</span> <span className="font-mono text-xs">{v}</span></span>)}</span> },
                      { key: "w", header: "Window (UTC)", cell: (m) => <Time at={m.window_start} className="text-xs" />, from: "md" },
                      { key: "v", header: "Measured", cell: (m) => m.measured?.map((y) => `${y.metric === "count" ? "flows" : `${y.metric} of ${y.field}`} ${number(y.value)} ${OPERATOR_SIGN[y.op]} ${number(y.threshold)}`).join(", ") }, { key: "f", header: "Example flows", cell: (m) => <FlowLinks ids={m.flow_ids ?? []} max={3} />, from: "lg" },
                    ]} />
                  ) : (
                    <Table label="Matching flows" rows={x.examples} rowKey={(m) => m.flow_id ?? 0} href={(m) => `/flows/${m.flow_id}`} empty={<Empty title="No flow matched" />} columns={[
                      { key: "f", header: "Flow", cell: (m) => <span className="text-ink">Flow {m.flow_id}</span> }, { key: "v", header: "Values", className: "max-w-none", cell: (m) => <span className="font-mono text-xs">{Object.entries(m.matched_values ?? {}).map(([k, v]) => `${k} ${v == null ? "missing" : String(v)}`).join(", ")}</span> }, { key: "t", header: "Started (UTC)", cell: (m) => <Time at={m.started_at} className="text-xs" />, from: "md" },
                    ]} />
                  )}
                </div>
              </Panel>
              {tested && <Panel title="Tested condition"><DefinitionText definition={tested.definition} /></Panel>}
            </div>
          )}
        </div>
      );
    }}</Query>
  );
}

/** "ruleA@2,ruleB" from a link of the rule pages. */
const fromLink = (text: string | undefined) => (text ?? "").split(",").filter(Boolean).map((r) => { const [rule, version] = r.split("@"); return { ...newCandidate(), rule, version: version ?? "" }; });

export function RuleTesting() {
  const url = useUrlState();
  const paging = usePaging(url, { sort: "created_at", size: 10 });
  const [candidates, setCandidates] = useState<CandidateDraft[]>(() => { const given = fromLink(url.get("rules")); return given.length ? given : [newCandidate()]; });
  const [captures, setCaptures] = useState<string[]>([]);
  const [sessions, setSessions] = useState<string[]>([]);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const run = url.get("run");
  const history = useGet("/api/v1/rules/tests", { params: { query: paging } });
  const iso = (t: string) => (t ? new Date(`${t}:00Z`).toISOString() : null);
  const start = useAction(
    () => unwrap(api().POST("/api/v1/rules/tests", { body: { candidates: candidatesOf(candidates), selection: { capture_ids: captures, session_ids: sessions, time_from: iso(from), time_to: iso(to) } } })),
    { refresh: ["/rules/tests"], onSuccess: (r) => url.set({ run: r.id }, { keepPage: true }) },
  );
  return (
    <>
      <PageHeader title="Rule Testing" description="See what a rule would have found in stored traffic before you enable it. Tests are dry runs: they never create alerts." />
      <div className="grid items-start gap-5 xl:grid-cols-2">
        <Panel title="What to test" description="Up to five rules, versions or thresholds"><CandidatePicker value={candidates} onChange={setCandidates} /></Panel>
        <Panel title="On which traffic" description="Nothing chosen: all stored captures and live sessions">
          <TrafficPicker captures={captures} sessions={sessions} onChange={(c, s) => { setCaptures(c); setSessions(s); }} />
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <Field label="From (UTC)">{(p) => <Input {...p} type="datetime-local" value={from} onChange={(e) => setFrom(e.target.value)} />}</Field>
            <Field label="To (UTC)">{(p) => <Input {...p} type="datetime-local" value={to} onChange={(e) => setTo(e.target.value)} />}</Field>
          </div>
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <Button variant="primary" busy={start.isPending} disabled={!candidates.some((c) => c.rule)} onClick={() => start.mutate()}><Play />Run the test</Button>
            <Link href="/validation" className="text-sm text-accent hover:underline">Measure against known attacks instead</Link>
          </div>
        </Panel>
      </div>
      {run && <TestRun key={run} id={run} />}
      <Panel title="Earlier tests" flush>
        <PagedTable label="Earlier tests" query={history} url={url} paging={paging} rowKey={(r) => r.id} onRow={(r) => url.set({ run: r.id }, { keepPage: true })} isSelected={(r) => r.id === run} noun="tests" empty={<Empty title="No test yet" />}
          columns={[
            { key: "at", header: "Time (UTC)", sort: "created_at", cell: (r) => <Time at={r.created_at} className="text-xs text-ink" /> }, { key: "f", header: "Flows", align: "right", cell: (r) => count((r.summary as { flows?: number }).flows) },
            { key: "c", header: "Compared", cell: (r) => { const c = (r.summary as { comparison?: Versus[] }).comparison ?? []; return c.length ? [c[0].baseline, ...c.map((x) => x.candidate)].join("; ") : "One candidate"; } }, { key: "s", header: "Status", cell: (r) => <StatusTag status={r.status} /> },
          ]} />
      </Panel>
    </>
  );
}
