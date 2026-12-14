"use client";

import { Crosshair, Play, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { Chart, ChartPanel } from "@/components/charts/chart";
import { barHeight, bars } from "@/components/charts/options";
import { PagedTable, Table } from "@/components/data-table";
import { ClassTag, SeverityTag, SourceTag, StatusTag, TextLink, Time } from "@/components/domain";
import { FilterBar, FilterSelect } from "@/components/filters";
import { useCrumb } from "@/components/shell/shell";
import { Button } from "@/components/ui/button";
import { Badge, Empty, Facts, Metric, MetricRow, Notice, PageHeader, Panel, Query, Segmented, Tabs } from "@/components/ui/display";
import { Checkbox, CheckField, Field, Input, Select } from "@/components/ui/form";
import { Confirm } from "@/components/ui/overlay";
import { CaseButton, JobStatus, ReportButton } from "@/components/workflow";
import { api, problems, unwrap, useAction, useGet, type Schemas } from "@/lib/api";
import { CLASS_ORDER, classColor, optionsOf } from "@/lib/domain";
import { between, count, entries, humanise, number, percent, score, seconds } from "@/lib/format";
import { isActive, usePaging, useUrlState } from "@/lib/hooks";
import type { AttackDetection, ClassMetrics, Condition, Confusion, Counts, RuleDefinition } from "@/lib/shapes";

import { ConditionBuilder, conditionOf, ConditionText, DefinitionText, emptyGroup, fieldLabel, OPERATOR_SIGN, type DraftGroup } from "./conditions";
import { ConfusionPanel } from "./evaluation";
import { useNames } from "./file-analysis";
import { CandidatePicker, candidatesOf, newCandidate, TrafficPicker, VersusTable, type Versus } from "./rule-testing";
import { useRuleFields } from "./rules";

type Kind = "dataset" | "replay" | "rules";
const KINDS: Record<Kind, { label: string; text: string }> = {
  dataset: { label: "Model on dataset rows", text: "Scores labelled rows of CIC-IDS-Collection that the model was not trained on." },
  replay: { label: "Full chain on a capture", text: "Replays a stored capture through flows, model, rules and checks, and compares the detections with what you know about it." },
  rules: { label: "Rules", text: "Measures rules, versions or thresholds on labelled rows or on stored traffic." },
};
const ATTACKS = CLASS_ORDER.filter((c) => c !== "Benign");

/* ---------------------------------------------------------------- configuration */

interface Label { name: string; group: DraftGroup }

function LabelEditor({ labels, onChange }: { labels: Label[]; onChange: (l: Label[]) => void }) {
  const info = useRuleFields();
  const set = (i: number, part: Partial<Label>) => onChange(labels.map((l, j) => (j === i ? { ...l, ...part } : l)));
  return (
    <div className="space-y-3">
      {labels.map((l, i) => (
        <div key={l.group.id} className="rounded-lg border p-3">
          <div className="mb-3 flex items-end gap-2">
            <Field label="These flows are" className="w-56">{(p) => <Select {...p} value={l.name} onChange={(name) => set(i, { name })} options={optionsOf(CLASS_ORDER, (c) => (c === "Benign" ? "Benign (normal)" : c))} />}</Field>
            <Button variant="ghost" size="icon" aria-label="Remove the label" className="ml-auto" onClick={() => onChange(labels.filter((_, j) => j !== i))}><Trash2 /></Button>
          </div>
          {info.data && <ConditionBuilder group={l.group} onChange={(group) => set(i, { group })} fields={info.data.fields} operators={info.data.operators} emptyText="Say which flows carry this label." />}
        </div>
      ))}
      <Button size="sm" onClick={() => onChange([...labels, { name: "Portscan", group: emptyGroup() }])}><Plus />Label some flows</Button>
    </div>
  );
}

function RowSelection({ value, onChange }: { value: { subset: "validation" | "test"; classes: string[]; benign: boolean; rows: string; seed: string }; onChange: (v: { subset: "validation" | "test"; classes: string[]; benign: boolean; rows: string; seed: string }) => void }) {
  const set = (part: Partial<typeof value>) => onChange({ ...value, ...part });
  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Rows of the dataset" hint={value.subset === "test" ? "Looking at test rows again and again makes them less independent." : "These rows were also used to choose settings."}>{(p) => <Select {...p} value={value.subset} onChange={(v) => set({ subset: v as "test" })} options={[{ value: "validation", label: "Validation rows" }, { value: "test", label: "Test rows" }]} />}</Field>
        <Field label="Rows per label">{(p) => <Input {...p} inputMode="numeric" value={value.rows} onChange={(e) => set({ rows: e.target.value })} />}</Field>
        <Field label="Random seed" hint="The same seed selects the same rows">{(p) => <Input {...p} inputMode="numeric" value={value.seed} onChange={(e) => set({ seed: e.target.value })} />}</Field>
      </div>
      <fieldset><legend className="mb-2 text-xs font-medium text-soft">Attack categories {value.classes.length === 0 && <span className="text-dim">(all)</span>}</legend>
        <div className="flex flex-wrap gap-x-5 gap-y-2">{ATTACKS.map((c) => <label key={c} className="flex cursor-pointer items-center gap-2"><Checkbox checked={value.classes.includes(c)} onCheckedChange={(on) => set({ classes: on ? [...value.classes, c] : value.classes.filter((x) => x !== c) })} /><ClassTag name={c} /></label>)}</div></fieldset>
      <CheckField label="Include benign rows" hint="Without them, false positives cannot be measured." checked={value.benign} onCheckedChange={(v) => set({ benign: v === true })} />
    </div>
  );
}

function Configure() {
  const router = useRouter();
  const url = useUrlState();
  const names = useNames();
  const info = useRuleFields();
  const rules = useGet("/api/v1/rules", { params: { query: { page_size: 100, sort: "name", order: "asc" } } });
  const kind = (url.get("kind") as Kind) ?? "dataset";
  const [name, setName] = useState("");
  const [model, setModel] = useState(url.get("model") ?? "");
  const [rows, setRows] = useState({ subset: "validation" as "validation" | "test", classes: [] as string[], benign: true, rows: "500", seed: "7" });
  const [capture, setCapture] = useState(url.get("capture") ?? "");
  const [chosenRules, setChosenRules] = useState<string[] | null>(null);
  const [labels, setLabels] = useState<Label[]>([]);
  const [benign, setBenign] = useState(false);
  const [candidates, setCandidates] = useState([newCandidate()]);
  const [target, setTarget] = useState<"rows" | "flows">("rows");
  const [traffic, setTraffic] = useState({ captures: [] as string[], sessions: [] as string[] });

  const models = names.models.filter((m) => (kind === "replay" ? m.feature_set === "capture" && m.kind !== "anomaly" : true));
  const active = models.find((m) => m.active_slots.includes(kind === "replay" ? "capture-classifier" : "flow-classifier"));
  const labelled = labels.map((l) => ({ label: l.name, ...conditionOf(l.group, info.data?.fields ?? []) }));
  const usesLabels = kind === "replay" || (kind === "rules" && target === "flows");
  const problem = !name.trim() ? "Give the run a name." : kind !== "replay" && !(kind === "rules" && target === "flows") && !(Number(rows.rows) > 0) ? "Rows per label needs a number."
    : kind === "replay" && !capture ? "Choose a capture." : kind === "rules" && !candidates.some((c) => c.rule) ? "Choose a rule."
    : usesLabels ? (labelled.find((l) => l.problem)?.problem ?? (labelled.some((l) => !l.condition) ? "Every label needs a condition." : labels.length === 0 ? "Label at least one kind of flow. Without known truth, nothing can be measured." : undefined)) : undefined;
  const selection = { subset: rows.subset, classes: rows.classes.length ? rows.classes : null, include_benign: rows.benign, rows_per_label: Number(rows.rows), seed: Number(rows.seed) || 0 };
  const truth = labelled.map((l) => ({ label: l.label, match: l.condition as never }));
  const start = useAction(() => {
    const title = name.trim();
    const body = kind === "dataset" ? { kind, name: title, model_version_id: model || active?.id || "", selection }
      : kind === "replay" ? { kind, name: title, capture_id: capture, model_version_id: model || null, rule_version_ids: chosenRules, labels: truth, unlabelled_is_benign: benign }
      : target === "rows" ? { kind, name: title, candidates: candidatesOf(candidates), rows: selection, labels: [], unlabelled_is_benign: false }
      : { kind, name: title, candidates: candidatesOf(candidates), flows: { capture_ids: traffic.captures, session_ids: traffic.sessions }, labels: truth, unlabelled_is_benign: benign };
    return unwrap(api().POST("/api/v1/validation-runs", { body: body as never }));
  }, { quiet: true, refresh: ["/validation-runs", "/jobs"], onSuccess: (r) => router.push(`/validation/${r.id}`) });
  return (
    <Panel title="New validation" description="Uses offline data only. Nothing is sent to a network, and no attack can be launched from here">
      <div className="space-y-5">
        <Segmented label="Kind of validation" value={kind} onChange={(k) => { url.set({ kind: k, model: null }); setModel(""); }} options={(Object.keys(KINDS) as Kind[]).map((k) => ({ value: k, label: KINDS[k].label }))} />
        <p className="text-sm text-dim">{KINDS[kind].text}</p>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Name" required>{(p) => <Input {...p} value={name} maxLength={200} placeholder={kind === "dataset" ? "Denial of service check" : kind === "replay" ? "Lab exercise, 11 December" : "SSH rule, three thresholds"} onChange={(e) => setName(e.target.value)} />}</Field>
          {kind !== "rules" && <Field label="Model">{(p) => <Select {...p} value={model || active?.id} onChange={setModel} options={models.map((m) => ({ value: m.id, label: `${m.name} v${m.version}`, hint: `${humanise(m.algorithm)}, ${m.feature_set} features${m.active_slots.length ? ", deployed" : ""}` }))} />}</Field>}
          {kind === "rules" && <div className="self-end"><Segmented label="Measure on" value={target} onChange={setTarget} options={[{ value: "rows", label: "Labelled dataset rows" }, { value: "flows", label: "Stored traffic" }]} /></div>}
        </div>
        {kind === "replay" && <Field label="Capture" required className="max-w-xl">{(p) => <Select {...p} value={capture} onChange={setCapture} placeholder="Choose a capture" options={names.captures.filter((c) => c.status === "ready").map((c) => ({ value: c.id, label: c.name, hint: `${count(c.flow_count)} flows` }))} />}</Field>}
        {kind === "replay" && (
          <fieldset><legend className="mb-2 text-xs font-medium text-soft">Rules</legend>
            <Segmented label="Rules to use" value={chosenRules ? "chosen" : "enabled"} onChange={(v) => setChosenRules(v === "chosen" ? [] : null)} options={[{ value: "enabled", label: "All enabled rules" }, { value: "chosen", label: "Only chosen rules" }]} />
            {chosenRules && <div className="mt-2 max-h-44 space-y-0.5 overflow-y-auto rounded-md border bg-base p-1.5">{rules.data?.items.length === 0 && <p className="px-2 py-1 text-sm text-dim">No rule exists.</p>}{rules.data?.items.map((r) => <label key={r.id} className="flex cursor-pointer items-center gap-2.5 rounded-sm px-2 py-1.5 text-sm hover:bg-raised"><Checkbox checked={chosenRules.includes(r.current.id)} onCheckedChange={(on) => setChosenRules(on ? [...chosenRules, r.current.id] : chosenRules.filter((x) => x !== r.current.id))} /><span className="flex-1 truncate">{r.name}</span><StatusTag status={r.status} /></label>)}</div>}
          </fieldset>
        )}
        {kind === "rules" && <CandidatePicker value={candidates} onChange={setCandidates} flowOnly={target === "rows"} />}
        {(kind === "dataset" || (kind === "rules" && target === "rows")) && <RowSelection value={rows} onChange={setRows} />}
        {kind === "rules" && target === "rows" && <p className="text-xs text-dim">Dataset rows have no addresses, ports or start times, so only rules for single flows can be measured on them. Conditions on missing fields stay undetermined.</p>}
        {kind === "rules" && target === "flows" && <TrafficPicker captures={traffic.captures} sessions={traffic.sessions} onChange={(c, s) => setTraffic({ captures: c, sessions: s })} />}
        {usesLabels && (
          <div><p className="mb-1 text-xs font-medium text-soft">What you know about this traffic</p><p className="mb-3 text-xs text-dim">For example from a lab protocol. The first label that matches a flow decides.</p>
            <LabelEditor labels={labels} onChange={setLabels} />
            <CheckField className="mt-3" label="Everything else is known to be normal" hint="Only tick this if it is true. Otherwise unlabelled flows are left out of the numbers." checked={benign} onCheckedChange={(v) => setBenign(v === true)} /></div>
        )}
        {start.error && <Notice kind="error" title={start.error.message}>{problems(start.error).map((p) => <p key={p}>{p}</p>)}</Notice>}
        <div className="flex items-center gap-3"><Button variant="primary" disabled={Boolean(problem)} busy={start.isPending} onClick={() => start.mutate()}><Play />Start the validation</Button>{problem && <span className="text-xs text-dim" role="status">{problem}</span>}</div>
      </div>
    </Panel>
  );
}

export function ValidationPage() {
  const url = useUrlState();
  const names = useNames();
  const paging = usePaging(url, { sort: "created_at" });
  const list = useGet("/api/v1/validation-runs", { params: { query: { ...paging, kind: url.get("only") as Kind | undefined, status: url.get("status") as "completed" | undefined } } }, { refetchInterval: (q) => (q.state.data?.items.some((r) => isActive(r.status)) ? 2000 : false) });
  return (
    <>
      <PageHeader title="Attack Simulation and Validation Lab" description="How much of a known attack is found, and how much normal traffic is flagged by mistake. Recorded data stands in for the attack." />
      <Configure />
      <Panel title="Validation history" flush actions={<FilterBar url={url} keys={["only", "status"]}><FilterSelect url={url} name="only" all="All kinds" options={(Object.keys(KINDS) as Kind[]).map((k) => ({ value: k, label: KINDS[k].label }))} /><FilterSelect url={url} name="status" all="All states" options={optionsOf(["pending", "running", "completed", "failed", "cancelled"], humanise)} /></FilterBar>}>
        <PagedTable label="Validation runs" query={list} url={url} paging={paging} rowKey={(r) => r.id} href={(r) => `/validation/${r.id}`} noun="runs" empty={<Empty icon={<Crosshair />} title="No validation yet" />} columns={[
          { key: "n", header: "Name", sort: "name", cell: (r) => <span className="font-medium text-ink">{r.name}</span> }, { key: "k", header: "Kind", cell: (r) => KINDS[r.kind as Kind]?.label ?? r.kind }, { key: "s", header: "Status", cell: (r) => <StatusTag status={r.status} /> },
          { key: "m", header: "Model", cell: (r) => names.model(r.model_version_id) ?? "–", from: "lg" }, { key: "c", header: "Capture", cell: (r) => names.capture(r.capture_id)?.name ?? "–", from: "xl" }, { key: "t", header: "Duration", align: "right", cell: (r) => between(r.started_at, r.completed_at), from: "lg" }, { key: "a", header: "Created (UTC)", sort: "created_at", cell: (r) => <Time at={r.created_at} className="text-xs" />, from: "md" },
        ]} />
      </Panel>
    </>
  );
}

/* ---------------------------------------------------------------- results */

interface CandidateResult {
  candidate: string; model_version_id?: string; matches?: number; flagged_flows?: number; undetermined?: number; definition?: RuleDefinition; attack_detection: AttackDetection; outcomes: Counts;
  per_label: { label: string; flagged: number; records: number; reliable: boolean; flagged_rate: number }[];
  classes?: { accuracy: number; macro_f1: number; weighted_f1: number; per_class: ClassMetrics[]; confusion_matrix: Confusion };
}
interface Results {
  candidates: CandidateResult[]; comparison?: Versus[]; records?: number; flows?: number; labelled_flows?: number; ground_truth?: string; kept_records?: Counts; selection?: { rows: number; labels: Counts };
  latency?: { mean_ms_per_record?: number; model_ms_per_flow?: number; replay_seconds?: number; packets_per_second?: number; engine_seconds?: number; inference_seconds?: number; note?: string; traffic_time_to_detection?: { median_seconds: number | null; maximum_seconds: number | null } | null };
  detection_events?: { id: number; title: string; source: string; severity: string; occurred_at: string }[];
}

const OUTCOMES: Record<string, { label: string; tone: "good" | "bad" | "warn" | "neutral" }> = {
  false_negative: { label: "Missed attack", tone: "bad" }, false_positive: { label: "False alarm", tone: "warn" }, true_positive: { label: "Found attack", tone: "good" }, true_negative: { label: "Correctly quiet", tone: "neutral" }, unlabelled: { label: "No label", tone: "neutral" },
};

/** Attack against benign as a small matrix, the same for models, rules and checks. */
function Outcome({ a }: { a: AttackDetection }) {
  const cell = (n: number, of: number, label: string, good: boolean) => <div className="rounded-md border px-3 py-2.5" style={{ background: `rgb(${good ? "47 163 199" : "240 80 110"} / ${0.04 + (of ? (n / of) * 0.26 : 0)})` }}><p className="text-lg font-semibold num">{count(n)}</p><p className="text-xs text-soft">{label}, {percent(of ? n / of : null, 1)}</p></div>;
  const attacks = a.true_positives + a.false_negatives;
  const benign = a.true_negatives + a.false_positives;
  return (
    <div className="grid grid-cols-[5rem_1fr_1fr] gap-2 text-sm">
      <span /><span className="text-xs text-dim">Reported</span><span className="text-xs text-dim">Not reported</span>
      <span className="self-center text-xs text-dim">Attack<br />{count(attacks)}</span>{cell(a.true_positives, attacks, "Found", true)}{cell(a.false_negatives, attacks, "Missed", false)}
      <span className="self-center text-xs text-dim">Normal<br />{count(benign)}</span>{cell(a.false_positives, benign, "False alarm", false)}{cell(a.true_negatives, benign, "Quiet", true)}
    </div>
  );
}

/** The server names a detector as "kind: name". */
const candidateName = (name: string) => name.replace(/^(behaviour|flow_rule|window_rule): (.+)$/, (_, kind: string, rest: string) => (kind === "behaviour" ? `Behaviour check: ${rest.replaceAll("-", " ")}` : `${humanise(kind)}: ${rest}`)).replace(/^anomaly detector$/, "Anomaly detector").replace(/(count|distinct|sum)(?:\((\w+)\))? (gte|gt|lte|lt|eq) /, (_, metric: string, field: string | undefined, op: string) => `${metric === "count" ? "flows" : `${metric === "distinct" ? "different" : "sum of"} ${fieldLabel(field ?? "")}`} ${OPERATOR_SIGN[op]} `);

function Records({ id, candidates, kept }: { id: string; candidates: string[]; kept?: Counts }) {
  const url = useUrlState();
  const paging = usePaging(url, { sort: "id", order: "asc" });
  const outcome = url.get("outcome") ?? "false_negative";
  const list = useGet("/api/v1/validation-runs/{run_id}/results", { params: { path: { run_id: id }, query: { ...paging, outcome: outcome as "false_negative", candidate: url.get("candidate") ?? candidates[0] } } });
  return (
    <Panel title="Single records" description={kept ? `At most ${count(kept[outcome])} of each outcome are kept per candidate. The counts above cover all records` : undefined} flush actions={<>
      {candidates.length > 1 && <Select aria-label="Candidate" className="w-64" value={url.get("candidate") ?? candidates[0]} onChange={(v) => url.set({ candidate: v })} options={optionsOf(candidates, candidateName)} />}
      <Segmented label="Outcome" value={outcome} onChange={(v) => url.set({ outcome: v })} options={["false_negative", "false_positive", "true_positive"].map((o) => ({ value: o, label: OUTCOMES[o].label }))} /></>}>
      <PagedTable label="Validation records" query={list} url={url} paging={paging} rowKey={(r) => r.id} href={(r) => (r.flow_id ? `/flows/${r.flow_id}` : undefined)} noun="records" empty={<Empty title={outcome === "false_negative" ? "No attack was missed" : outcome === "false_positive" ? "No false alarm" : "No record"} />} columns={[
        { key: "r", header: "Record", cell: (r) => <span className="text-ink">{r.flow_id ? `Flow ${r.flow_id}` : `Dataset row ${count(r.source_row)}`}</span> }, { key: "t", header: "Truth", cell: (r) => <span className="flex items-center gap-2"><ClassTag name={r.truth} />{(r.details as { label?: string }).label && (r.details as { label?: string }).label !== r.truth && <span className="text-xs text-dim">{(r.details as { label: string }).label}</span>}</span> },
        { key: "p", header: "Result", cell: (r) => (r.predicted && [...CLASS_ORDER, "Attack"].includes(r.predicted) ? <ClassTag name={r.predicted} confidence={r.confidence} /> : (humanise(r.predicted) ?? "–")) }, { key: "o", header: "Outcome", cell: (r) => <Badge tone={OUTCOMES[r.outcome]?.tone}>{OUTCOMES[r.outcome]?.label ?? r.outcome}</Badge> },
      ]} />
    </Panel>
  );
}

function ResultView({ r }: { r: Results }) {
  const [chosen, setChosen] = useState(() => [...r.candidates].sort((x, y) => (y.attack_detection.f1 ?? 0) - (x.attack_detection.f1 ?? 0))[0]?.candidate);
  const c = r.candidates.find((x) => x.candidate === chosen) ?? r.candidates[0];
  if (!c) return <Empty title="The run has no result" />;
  const a = c.attack_detection;
  const attacks = c.per_label.filter((l) => l.label !== "Benign").sort((x, y) => x.flagged_rate - y.flagged_rate);
  const benign = c.per_label.find((l) => l.label === "Benign");
  return (
    <div className="space-y-5">
      {r.candidates.length > 1 && (
        <Panel title="Detectors side by side" description="Choose one to see its details. A flow counts as found when the detector reported it" flush>
          <Table label="Candidates" rows={r.candidates} rowKey={(x) => x.candidate} onRow={(x) => setChosen(x.candidate)} isSelected={(x) => x === c} columns={[
            { key: "n", header: "Detector", cell: (x) => <span className="font-medium text-ink">{candidateName(x.candidate)}</span> }, { key: "r", header: "Attacks found", align: "right", cell: (x) => percent(x.attack_detection.recall) }, { key: "p", header: "Precision", align: "right", cell: (x) => percent(x.attack_detection.precision) },
            { key: "f", header: "F1", align: "right", cell: (x) => score(x.attack_detection.f1), from: "md" }, { key: "x", header: "False alarms", align: "right", cell: (x) => `${count(x.attack_detection.false_positives)} (${percent(x.attack_detection.false_positive_rate, 2)})`, from: "md" }, { key: "m", header: "Missed", align: "right", cell: (x) => count(x.attack_detection.false_negatives) },
          ]} />
        </Panel>
      )}
      <MetricRow>
        <Metric label="Attacks found" value={percent(a.recall)} note={`${count(a.true_positives)} of ${count(a.true_positives + a.false_negatives)}`} /><Metric label="Precision" value={percent(a.precision)} note="Reports that were attacks" /><Metric label="F1" value={score(a.f1)} />
        <Metric label="False alarms" value={percent(a.false_positive_rate, 2)} note={a.false_positive_rate == null ? "No normal records" : `${count(a.false_positives)} of ${count(a.false_positives + a.true_negatives)}`} /><Metric label="Records" value={count(a.records)} note={r.flows && r.labelled_flows != null ? `${count(r.labelled_flows)} of ${count(r.flows)} flows have a label` : undefined} />
        <Metric label="Time per record" value={r.latency?.mean_ms_per_record != null || r.latency?.model_ms_per_flow != null ? `${number(r.latency.mean_ms_per_record ?? r.latency.model_ms_per_flow, 3)} ms` : "–"} note="Model only" />
      </MetricRow>
      <div className="grid items-start gap-5 xl:grid-cols-2">
        <Panel title="Attack or normal" description={candidateName(c.candidate)}><Outcome a={a} />{c.definition && <div className="mt-4 border-t pt-4"><DefinitionText definition={c.definition} /></div>}</Panel>
        <ChartPanel title="Found per attack label" description={`Weakest first${benign ? `. ${percent(benign.flagged_rate, 2)} of the benign records were flagged` : ""}`} empty={attacks.length ? undefined : "No attack in this selection"} table={{ columns: ["Label", "Records", "Found"], rows: attacks.map((l) => [l.label, count(l.records), percent(l.flagged_rate, 1)]) }}>
          <div tabIndex={0} className="max-h-[26rem] overflow-y-auto"><Chart label="Share of records found per attack label" height={barHeight(attacks.length)} option={bars(attacks.map((l) => ({ name: l.label, value: l.flagged_rate, color: classColor(l.label), note: `${count(l.flagged)} of ${count(l.records)} records${l.reliable ? "" : ". Few records, so this is unstable"}` })), { format: (v) => percent(v, 1), max: 1, labelWidth: 150 })} /></div>
        </ChartPanel>
        {c.classes && <ConfusionPanel matrix={c.classes.confusion_matrix} />}
        {c.classes && <Panel title="Results per class" description={`Accuracy ${score(c.classes.accuracy)}, macro F1 ${score(c.classes.macro_f1)}`} flush><Table label="Results per class" rows={c.classes.per_class} rowKey={(x) => x.class} columns={[{ key: "c", header: "Class", cell: (x) => <span className="flex items-center gap-2"><ClassTag name={x.class} />{!x.reliable && <Badge tone="warn">Few rows</Badge>}</span> }, { key: "p", header: "Precision", align: "right", cell: (x) => score(x.precision) }, { key: "r", header: "Recall", align: "right", cell: (x) => score(x.recall) }, { key: "f", header: "F1", align: "right", cell: (x) => score(x.f1) }, { key: "s", header: "Rows", align: "right", cell: (x) => count(x.support) }]} /></Panel>}
      </div>
      {Boolean(r.comparison?.length) && <Panel title="Differences between the candidates" flush><VersusTable items={r.comparison!} stored={r.flows != null || r.selection == null} /></Panel>}
      {r.detection_events && <Panel title="Detection events" description="Raised during the replay. They created no alerts" flush><div tabIndex={0} className="max-h-96 overflow-y-auto"><Table label="Detection events" rows={r.detection_events} rowKey={(e) => e.id} href={(e) => `/detections/${e.id}`} empty={<Empty title="No detector reported anything" />} columns={[{ key: "s", header: "Severity", cell: (e) => <SeverityTag severity={e.severity} /> }, { key: "t", header: "Detection", cell: (e) => <span className="block truncate text-ink">{e.title}</span> }, { key: "q", header: "Source", cell: (e) => <SourceTag source={e.source} />, from: "md" }, { key: "o", header: "Traffic time (UTC)", cell: (e) => <Time at={e.occurred_at} className="text-xs" />, from: "lg" }]} /></div></Panel>}
    </div>
  );
}

interface Config { selection?: { subset: string; classes: string[] | null; rows_per_label: number; seed: number; include_benign: boolean }; rows?: Config["selection"] | null; labels?: { label: string; match: Condition }[]; unlabelled_is_benign?: boolean; rule_version_ids?: string[] | null }

function Setup({ v }: { v: Schemas["ValidationOut"] }) {
  const names = useNames();
  const c = v.configuration as Config;
  const rows = c.selection ?? c.rows;
  const latency = (v.results as Results | null)?.latency;
  return (
    <div className="grid items-start gap-5 xl:grid-cols-2">
      <Panel title="Configuration"><Facts items={[
        { label: "Kind", value: KINDS[v.kind as Kind]?.label ?? v.kind }, v.model_version_id ? { label: "Model", value: <TextLink href={`/models/${v.model_version_id}`}>{names.model(v.model_version_id) ?? "Open"}</TextLink> } : null, v.capture_id ? { label: "Capture", value: <TextLink href={`/captures/${v.capture_id}`}>{names.capture(v.capture_id)?.name ?? "Open"}</TextLink> } : null, v.session_id ? { label: "Replay", value: <TextLink href={`/monitoring/${v.session_id}`}>Open the session</TextLink> } : null,
        rows ? { label: "Dataset rows", value: `${humanise(rows.subset)}, up to ${count(rows.rows_per_label)} per label, seed ${rows.seed}` } : null, rows ? { label: "Attack categories", value: rows.classes?.join(", ") ?? "All" } : null, rows ? { label: "Benign rows", value: rows.include_benign ? "Included" : "Left out" } : null,
        v.kind === "replay" ? { label: "Rules", value: c.rule_version_ids ? `${count(c.rule_version_ids.length)} chosen` : "All that were enabled" } : null, { label: "Started", value: <Time at={v.started_at} /> }, { label: "Duration", value: between(v.started_at, v.completed_at) },
        latency?.replay_seconds != null ? { label: "Replay", value: `${seconds(latency.replay_seconds)}, ${number(latency.packets_per_second, 3)} packets per second` } : null, latency?.traffic_time_to_detection?.median_seconds != null ? { label: "Capture time until detection", value: `Median ${seconds(latency.traffic_time_to_detection.median_seconds)}` } : null,
      ]} /></Panel>
      <div className="space-y-5">
        {Boolean(c.labels?.length) && <Panel title="Known truth"><ul className="space-y-3">{c.labels!.map((l, i) => <li key={i} className="text-sm"><ClassTag name={l.label} /><div className="mt-1 text-soft"><ConditionText condition={l.match} /></div></li>)}</ul><p className="mt-3 text-xs text-dim">{c.unlabelled_is_benign ? "All other flows count as normal." : "Other flows are not counted."}</p></Panel>}
        <Panel title="What these numbers do not show"><ul className="list-disc space-y-1.5 pl-4 text-sm text-soft">{v.limitations.map((l) => <li key={l}>{l}</li>)}</ul></Panel>
        {(v.results as Results | null)?.selection && <Panel title="Rows per label"><Facts columns={2} items={entries((v.results as unknown as Results).selection!.labels).map(([k, n]) => ({ label: k, value: count(n) }))} /></Panel>}
      </div>
    </div>
  );
}

export function ValidationDetail() {
  const { id } = useParams<{ id: string }>();
  const url = useUrlState();
  const router = useRouter();
  const path = { params: { path: { run_id: id } } };
  const q = useGet("/api/v1/validation-runs/{run_id}", path, { refetchInterval: (s) => (isActive(s.state.data?.status) ? 1500 : false) });
  const remove = useAction(() => api().DELETE("/api/v1/validation-runs/{run_id}", path), { success: "Validation deleted", onSuccess: () => router.push("/validation") });
  useCrumb(q.data?.name);
  return (
    <Query query={q} rows={8}>{(v) => {
      const r = v.results as Results | null;
      const done = v.status === "completed" && r;
      return (
        <>
          <PageHeader title={v.name} meta={<><StatusTag status={v.status} /><span>{KINDS[v.kind as Kind]?.label ?? v.kind}</span><Badge tone="blue">Offline evaluation</Badge><Time at={v.created_at} /></>}
            actions={<>{v.session_id && <Button asChild><Link href={`/monitoring/${v.session_id}`}>Open the replay</Link></Button>}{done && <CaseButton label="Use as evidence" evidence={{ kind: "validation", id: v.id, title: v.name }} suggestedTitle={v.name} />}<ReportButton kind="validation" recordId={v.id} disabled={!done} variant="primary" /><Confirm trigger={<Button size="icon" variant="danger" aria-label="Delete the validation" disabled={isActive(v.status)}><Trash2 /></Button>} title="Delete this validation?" action="Delete validation" onConfirm={() => remove.mutate()}>The results are removed. The server refuses when a case uses them as evidence.</Confirm></>} />
          {isActive(v.status) && <JobStatus id={v.job_id} title="Validation" onEnd={() => q.refetch()} />}
          {v.status === "failed" && <Notice kind="error" title="The validation failed">{v.error_message}</Notice>}
          {done ? <Tabs value={url.get("tab") ?? "results"} onChange={(tab) => url.set({ tab, sort: null, order: null })} items={[
            { value: "results", label: "Results", content: <ResultView r={r} /> }, { value: "records", label: "Missed attacks and false alarms", content: <Records id={v.id} candidates={r.candidates.map((c) => c.candidate)} kept={r.kept_records} /> }, { value: "setup", label: "Configuration and limits", content: <Setup v={v} /> },
          ]} /> : <Setup v={v} />}
        </>
      );
    }}</Query>
  );
}
