"use client";

import { Check, CircleSlash, Eye, FolderSearch, Network, Undo2 } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState, type ReactNode } from "react";

import { PagedTable, Table, type Column } from "@/components/data-table";
import { Address, ClassTag, OriginTag, Path, SeverityTag, SourceTag, StatusTag, TextLink, Time } from "@/components/domain";
import { FilterBar, FilterSelect, FilterText, TimeRange } from "@/components/filters";
import { contextHref, query, wholeAddress } from "@/components/links";
import { useCrumb } from "@/components/shell/shell";
import { Button } from "@/components/ui/button";
import { Badge, Empty, Facts, Loading, Notice, PageHeader, Panel, Query } from "@/components/ui/display";
import { Field, Textarea } from "@/components/ui/form";
import { Dialog, Tip } from "@/components/ui/overlay";
import { CaseButton, ReportButton } from "@/components/workflow";
import { api, unwrap, useAction, useGet, type Schemas } from "@/lib/api";
import { ALERT_STATUSES, optionsOf, SEVERITIES, SOURCES } from "@/lib/domain";
import { between, count, entries, humanise, number, percent, seconds, time } from "@/lib/format";
import { usePaging, useTimeRange, useUrlState, type UrlState } from "@/lib/hooks";
import type { RuleDefinition, WindowCondition } from "@/lib/shapes";

import { DefinitionText, OPERATOR_SIGN } from "./conditions";
import { ALERT_COLUMNS } from "./command-centre";
import type { Observation } from "./explanations";
import { useNames } from "./file-analysis";
import { Probabilities } from "./prediction";
import { FLOW_COLUMNS, type Flow } from "./traffic";

type Detection = Schemas["DetectionSummary"];
type AlertStatus = Schemas["AlertStatusIn"]["status"];
type Source = "model" | undefined;
type Severity = "low" | undefined;

const SOURCE_OPTIONS = optionsOf(Object.keys(SOURCES), (s) => SOURCES[s].label);
const SEVERITY_OPTIONS = optionsOf(SEVERITIES, humanise);

/* ---------------------------------------------------------------- detections */

const DETECTION_COLUMNS: Column<Detection>[] = [
  { key: "severity", header: "Severity", sort: "severity", className: "w-24", cell: (d) => <SeverityTag severity={d.severity} /> },
  { key: "title", header: "Detection", cell: (d) => <span className="block truncate text-ink">{d.title}</span> },
  { key: "source", header: "Source", cell: (d) => <SourceTag source={d.source} />, from: "md" },
  { key: "origin", header: "Traffic", cell: (d) => <OriginTag origin={d.origin} />, from: "xl" },
  { key: "value", header: "Measured", align: "right", cell: (d) => (d.confidence != null ? `${percent(d.confidence, 0)} confidence` : d.score != null ? `${number(d.score)} of ${number(d.threshold)}` : "–"), from: "lg" },
  { key: "time", header: "Traffic time (UTC)", sort: "occurred_at", cell: (d) => <Time at={d.occurred_at} className="text-xs" />, from: "lg" },
];

export function DetectionTable({ url, captureId, sessionId, flowId, origin }: { url: UrlState; captureId?: string; sessionId?: string; flowId?: number; origin?: "capture" | "replay" | "live" }) {
  const paging = usePaging(url, { sort: "occurred_at" });
  const list = useGet("/api/v1/detections", { params: { query: { ...paging, capture_id: captureId, session_id: sessionId, flow_id: flowId, origin, source: url.get("source") as Source, severity: url.get("severity") as Severity } } });
  return (
    <Panel title="Detections" description={origin === "replay" ? "Replays never create alerts" : undefined} flush actions={!flowId && <FilterBar url={url} keys={["source", "severity"]}><FilterSelect url={url} name="source" all="All sources" options={SOURCE_OPTIONS} /><FilterSelect url={url} name="severity" all="All severities" options={SEVERITY_OPTIONS} /></FilterBar>}>
      <PagedTable label="Detections" query={list} url={url} paging={paging} columns={DETECTION_COLUMNS} rowKey={(d) => d.id} href={(d) => `/detections/${d.id}`} noun="detections"
        empty={<Empty title={flowId ? "No detector reported this flow" : "No detections"} className="py-8">{flowId ? "That does not prove that the flow is harmless." : undefined}</Empty>} />
    </Panel>
  );
}

interface Evidence {
  model?: string; predicted?: string; probabilities?: Record<string, number>; detector?: string; observations?: Observation[]; rule?: string; rule_version?: number; matched_values?: Record<string, unknown>;
  check?: string; description?: string; group?: Record<string, string>; measured?: (Omit<WindowCondition, "value"> & { value: number; threshold: number })[]; window_start?: string; window_seconds?: number; flows?: number; flows_linked?: number;
}

/** What the detector measured. Every source has its own form, because their values are not comparable. */
export function EvidenceView({ detection: d }: { detection: Schemas["DetectionOut"] }) {
  const e = d.evidence as Evidence;
  if (d.source === "model" && e.probabilities) return <Panel title="Evidence" description={`Class probabilities of ${e.model}`}><Probabilities values={e.probabilities} predicted={e.predicted ?? ""} /></Panel>;
  if (d.source === "anomaly") return (
    <Panel title="Evidence" description={`Score ${number(d.score)}, threshold ${number(d.threshold)}. Not a probability`} flush>
      <Table label="Most unusual features" rows={e.observations ?? []} rowKey={(o) => o.feature} columns={[{ key: "f", header: "Feature", cell: (o) => <span className="text-ink">{o.feature}</span> }, { key: "v", header: "This flow", align: "right", cell: (o) => <span className="text-ink">{number(o.value)}</span> }, { key: "m", header: "Usual median", align: "right", cell: (o) => number(o.reference_median) }, { key: "r", header: "Usual range", align: "right", cell: (o) => `${number(o.reference_p01)} to ${number(o.reference_p99)}`, from: "md" }]} />
    </Panel>
  );
  return (
    <Panel title="Evidence" description={e.description ?? (e.rule ? `Rule ${e.rule}, version ${e.rule_version}` : undefined)}>
      {e.measured && <ul className="mb-4 space-y-2">{e.measured.map((m, i) => <li key={i} className="flex items-baseline justify-between gap-4 rounded-md border bg-base px-3 py-2"><span className="text-sm text-soft">{humanise(m.metric)}{m.field ? ` of ${m.field}` : " of flows"}</span><span className="num"><b className="text-[0.9375rem] font-semibold text-ink">{number(m.value)}</b><span className="ml-2 text-xs text-dim">{OPERATOR_SIGN[m.op] ?? m.op} {number(m.threshold)}</span></span></li>)}</ul>}
      <Facts items={[
        ...Object.entries(e.group ?? {}).map(([k, v]) => ({ label: humanise(k), value: String(v), mono: true })),
        ...Object.entries(e.matched_values ?? {}).map(([k, v]) => ({ label: k, value: v == null ? "missing" : String(v), mono: true })),
        e.window_start ? { label: "Window", value: `${time(e.window_start)} UTC, ${seconds(e.window_seconds)}` } : null,
        e.flows != null ? { label: "Flows in the window", value: e.flows_linked != null && e.flows_linked < e.flows ? `${count(e.flows)}, ${count(e.flows_linked)} linked` : count(e.flows) } : null,
      ]} />
    </Panel>
  );
}

function DetectorPanel({ d }: { d: Schemas["DetectionDetail"] }) {
  const x = d.detection;
  return (
    <Panel title="Detector">
      <Facts items={[
        { label: "Source", value: <SourceTag source={x.source} /> }, { label: "Type", value: x.detection_type },
        d.model ? { label: "Model", value: <TextLink href={`/models/${d.model.id}`}>{`${d.model.name} v${d.model.version}`}</TextLink> } : null,
        d.rule ? { label: "Rule", value: <TextLink href={`/rules/${d.rule.rule_id}`}>{`${d.rule.name}, version ${d.rule.version}`}</TextLink> } : null,
        x.builtin ? { label: "Built-in check", value: x.builtin, mono: true } : null,
        { label: "Traffic", value: <span className="inline-flex items-center gap-2"><OriginTag origin={x.origin} /><TextLink href={contextHref(x) ?? "/flows"}>{x.session_id ? "Open the session" : "Open the capture"}</TextLink></span> },
        { label: "Time span", value: between(x.occurred_at, x.ended_at) }, { label: "Recorded", value: <Time at={x.created_at} /> },
        x.prediction_id ? { label: "Prediction", value: <TextLink href={`/predictions/${x.prediction_id}`}>{`Prediction ${x.prediction_id}`}</TextLink> } : null,
        x.anomaly_id ? { label: "Comparison", value: <TextLink href={`/anomalies/${x.anomaly_id}`}>With normal traffic</TextLink> } : null,
      ]} />
      <p className="mt-3 text-xs text-dim">Severity: {x.severity_basis}</p>
      {d.rule && <div className="mt-3 rounded-md border bg-base p-3 text-xs"><DefinitionText definition={d.rule.definition as unknown as RuleDefinition} /></div>}
    </Panel>
  );
}

function LinkedFlows({ flows }: { flows: Schemas["FlowSummary"][] }) {
  const columns = FLOW_COLUMNS.filter((c) => c.key !== "result") as Column<Flow>[];
  return <Panel title="Flows behind this detection" description={`${count(flows.length)} linked ${flows.length === 1 ? "flow" : "flows"}`} flush><div tabIndex={0} className="max-h-[30rem] overflow-y-auto"><Table label="Linked flows" columns={columns} rows={flows as Flow[]} rowKey={(f) => f.id} href={(f) => `/flows/${f.id}`} empty={<Empty title="No flow is linked" />} /></div></Panel>;
}

export function DetectionDetail() {
  const { id } = useParams<{ id: string }>();
  const q = useGet("/api/v1/detections/{detection_id}", { params: { path: { detection_id: Number(id) } } });
  useCrumb(q.data ? `Detection ${q.data.detection.id}` : undefined);
  return (
    <Query query={q} rows={8}>{(d) => (
      <>
        <PageHeader title={d.detection.title} meta={<><SeverityTag severity={d.detection.severity} /><SourceTag source={d.detection.source} /><OriginTag origin={d.detection.origin} /><span>{time(d.detection.occurred_at)} UTC</span></>}
          actions={d.alert_id ? <Button asChild variant="primary"><Link href={`/alerts/${d.alert_id}`}>Open the alert</Link></Button> : d.detection.flow_id ? <CaseButton variant="primary" targets={[{ kind: "flow", id: d.detection.flow_id }]} suggestedTitle={d.detection.title} suggestedSeverity={d.detection.severity} /> : undefined} />
        {!d.alert_id && <Notice>No alert belongs to this detection. Replays and detections of level “info” never create one.</Notice>}
        <div className="grid items-start gap-5 xl:grid-cols-2"><EvidenceView detection={d.detection} /><DetectorPanel d={d} /></div>
        <LinkedFlows flows={d.flows} />
      </>
    )}</Query>
  );
}

/* ---------------------------------------------------------------- status changes */

const ACTIONS: { status: AlertStatus; label: string; icon: ReactNode; from: string[]; note?: string }[] = [
  { status: "acknowledged", label: "Acknowledge", icon: <Eye />, from: ["new", "investigating"] },
  { status: "investigating", label: "Reopen", icon: <Undo2 />, from: ["resolved", "false_positive"] },
  { status: "resolved", label: "Resolve", icon: <Check />, from: ["new", "acknowledged", "investigating"], note: "What was the result?" },
  { status: "false_positive", label: "False positive", icon: <CircleSlash />, from: ["new", "acknowledged", "investigating"], note: "Why is this harmless?" },
];

/** The status changes that the server accepts from here. Closing an alert needs a reason. */
function StatusActions({ statuses, change, size }: { statuses: string[]; change: (status: AlertStatus, note: string | null) => Promise<unknown>; size?: "sm" }) {
  const [asking, setAsking] = useState<(typeof ACTIONS)[number]>();
  const [note, setNote] = useState("");
  const run = useAction(({ status, text }: { status: AlertStatus; text: string | null }) => change(status, text), { refresh: ["/alerts", "/alert-groups", "/analytics", "/timeline", "/inference"], success: "Status changed", onSuccess: () => { setAsking(undefined); setNote(""); } });
  return (
    <>
      {ACTIONS.filter((a) => statuses.some((s) => a.from.includes(s))).map((a) => (
        <Button key={a.status} size={size} busy={run.isPending && run.variables?.status === a.status} onClick={() => (a.note ? setAsking(a) : run.mutate({ status: a.status, text: null }))}>{a.icon}{a.label}</Button>
      ))}
      <Dialog open={Boolean(asking)} onOpenChange={(o) => !o && setAsking(undefined)} title={asking?.status === "resolved" ? "Resolve" : "Mark as false positive"} description={asking?.status === "false_positive" ? "If the alert came from a model, this is also kept as your verdict on the prediction. Nothing is retrained." : "The reason is kept in the history of the alert."}
        footer={<><Button onClick={() => setAsking(undefined)}>Cancel</Button><Button variant="primary" disabled={!note.trim()} busy={run.isPending} onClick={() => asking && run.mutate({ status: asking.status, text: note.trim() })}>Save</Button></>}>
        <Field label={asking?.note ?? "Reason"} required>{(p) => <Textarea {...p} value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} autoFocus />}</Field>
      </Dialog>
    </>
  );
}

/* ---------------------------------------------------------------- alert queue */

const ALERT_KEYS = ["search", "address", "status", "severity", "source", "type", "group", "range", "from", "to", "capture", "session", "rule"];

export function AlertList() {
  const url = useUrlState();
  const paging = usePaging(url, { sort: "created_at" });
  const range = useTimeRange(url);
  const address = wholeAddress(url.get("address"));
  const [chosen, setChosen] = useState(new Set<string>());
  const list = useGet("/api/v1/alerts", { params: { query: {
    ...paging, status: url.get("status") as "new" | undefined, severity: url.get("severity") as Severity, source: url.get("source") as Source, detection_type: url.get("type"), group_id: url.get("group"), capture_id: url.get("capture"), session_id: url.get("session"), rule_id: url.get("rule"),
    search: url.get("search"), address: address.value, time_from: range.time_from, time_to: range.time_to } } }, { refetchInterval: 15_000 });
  const picked = list.data?.items.filter((a) => chosen.has(a.id)) ?? [];
  const type = url.get("type");
  return (
    <>
      <PageHeader title="Alerts" description="Detections that ask for a decision. Severity says how urgent the review is, not how likely an attack is."
        actions={<><Button asChild><Link href="/correlation"><FolderSearch />Grouped view</Link></Button>{url.get("search") || url.get("rule") ? <Tip text="Reports cannot be limited by search text or by rule. Clear that filter first."><span tabIndex={0}><ReportButton kind="alerts" disabled /></span></Tip> : <ReportButton kind="alerts" parameters={Object.fromEntries(Object.entries({ time_from: range.time_from, time_to: range.time_to, status: url.get("status"), severity: url.get("severity"), source: url.get("source"), detection_type: url.get("type"), address: address.value, capture_id: url.get("capture"), session_id: url.get("session"), group_id: url.get("group") }).filter(([, v]) => v))} />}</>} />
      <Panel flush>
        <div className="border-b px-4 py-3">
          <FilterBar url={url} keys={ALERT_KEYS}>
            <FilterText url={url} name="search" placeholder="Search alerts" />
            <FilterText url={url} name="address" placeholder="IP address" className="w-40" />
            <FilterSelect url={url} name="status" all="All statuses" options={optionsOf(ALERT_STATUSES, humanise)} />
            <FilterSelect url={url} name="severity" all="All severities" options={SEVERITY_OPTIONS} />
            <FilterSelect url={url} name="source" all="All sources" options={SOURCE_OPTIONS} />
            <TimeRange url={url} />
            {type && <Badge tone="accent">Category {type}</Badge>}{url.get("group") && <Badge tone="accent">One alert group</Badge>}{url.get("rule") && <Badge tone="accent">One rule</Badge>}{(url.get("capture") || url.get("session")) && <Badge tone="accent">One traffic source</Badge>}
          </FilterBar>
          {address.incomplete && <p className="mt-2 text-xs text-dim">Type the whole address, for example 10.0.0.5. The list is not filtered by address yet.</p>}
        </div>
        {chosen.size > 0 && (
          <div className="flex flex-wrap items-center gap-2 border-b bg-accent/[0.05] px-4 py-2 text-sm">
            <span className="mr-1">{count(chosen.size)} selected</span>
            <StatusActions size="sm" statuses={picked.length ? [...new Set(picked.map((a) => a.status))] : [...ALERT_STATUSES]} change={async (status, note) => { const r = await unwrap(api().POST("/api/v1/alerts/status", { body: { alert_ids: [...chosen], status, note } })); setChosen(new Set()); return r; }} />
            <CaseButton size="sm" variant="primary" targets={[...chosen].map((id) => ({ kind: "alert", id }))} suggestedTitle={picked[0]?.title} suggestedSeverity={picked[0]?.severity} onDone={() => setChosen(new Set())} />
            <Button size="sm" variant="ghost" onClick={() => setChosen(new Set())}>Clear selection</Button>
          </div>
        )}
        <PagedTable label="Alerts" query={list} url={url} paging={paging} columns={ALERT_COLUMNS} rowKey={(a) => a.id} href={(a) => `/alerts/${a.id}`} noun="alerts" selection={{ ids: chosen, change: setChosen }}
          empty={url.active(ALERT_KEYS) ? <Empty title="No alert matches these filters" /> : <Empty title="No alerts">Detections above the level “info” in captures and live sessions create alerts. Replays, rule tests and validation runs never do.</Empty>} />
      </Panel>
    </>
  );
}

function History({ id }: { id: string }) {
  const q = useGet("/api/v1/alerts/{alert_id}/history", { params: { path: { alert_id: id } } });
  return (
    <Panel title="History">
      {!q.data ? <Loading rows={3} /> : q.data.length === 0 ? <p className="text-sm text-dim">Nobody has worked on this alert yet.</p> : (
        <ol className="space-y-3">{q.data.map((h) => <li key={h.id} className="border-l-2 border-line-strong pl-3"><p className="text-sm">{humanise(h.action)}</p>{Boolean((h.details as { note?: string }).note) && <p className="text-sm text-soft">{(h.details as { note: string }).note}</p>}<p className="text-xs text-dim"><Time at={h.created_at} /> UTC</p></li>)}</ol>
      )}
    </Panel>
  );
}

export function AlertDetail() {
  const { id } = useParams<{ id: string }>();
  const q = useGet("/api/v1/alerts/{alert_id}", { params: { path: { alert_id: id } } });
  const a = q.data;
  const d = useGet("/api/v1/detections/{detection_id}", { params: { path: { detection_id: a?.detection.id ?? 0 } } }, { enabled: Boolean(a) });
  const group = useGet("/api/v1/alert-groups/{group_id}", { params: { path: { group_id: a?.group_id ?? "" } } }, { enabled: Boolean(a) });
  useCrumb(a?.title);
  return (
    <Query query={q} rows={8}>{(a) => {
      const x = a.detection;
      const scope = { capture: x.session_id ? null : x.capture_id, session: x.session_id };
      return (
        <>
          <PageHeader title={a.title} description={a.description} meta={<><SeverityTag severity={a.severity} /><StatusTag status={a.status} /><SourceTag source={x.source} /><span>{time(a.occurred_at)} UTC</span></>}
            actions={<><StatusActions statuses={[a.status]} change={(status, note) => unwrap(api().POST("/api/v1/alerts/{alert_id}/status", { params: { path: { alert_id: a.id } }, body: { status, note } }))} /><CaseButton variant="primary" targets={[{ kind: "alert", id: a.id }]} suggestedTitle={a.title} suggestedSeverity={a.severity} /></>} />
          {a.resolution_note && <Notice title={`${humanise(a.status)}`}>{a.resolution_note}</Notice>}
          <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-[minmax(0,1fr)_23rem]">
            <div className="space-y-5">
              <EvidenceView detection={x} />
              {d.data ? <LinkedFlows flows={d.data.flows} /> : <Loading rows={4} />}
            </div>
            <div className="space-y-5">
              <Panel title="Hosts">
                <Facts items={[{ label: "From", value: <Address ip={x.src_ip} /> }, { label: "To", value: <Address ip={x.dst_ip} port={x.dst_port} /> }, { label: "Protocol", value: x.protocol ?? "Several or unknown" }]} />
                <div className="mt-3 flex flex-wrap gap-2"><Button asChild size="sm"><Link href={query("/topology", { ...scope, address: x.src_ip })}><Network />Topology</Link></Button><Button asChild size="sm"><Link href={query("/timeline", { address: x.src_ip })}>Timeline</Link></Button>{x.src_ip && <Button asChild size="sm"><Link href={query("/hunting", { kind: "alert", id: a.id })}>Explore connections</Link></Button>}</div>
              </Panel>
              <Panel title="Alert group" actions={<Button asChild variant="link" className="text-xs"><Link href={`/correlation/${a.group_id}`}>Open the group</Link></Button>}>
                {group.data ? <Facts items={[{ label: "Alerts of this kind", value: count(group.data.alert_count) }, { label: "First", value: <Time at={group.data.first_occurrence} /> }, { label: "Last", value: <Time at={group.data.last_occurrence} /> }, { label: "Related groups", value: count(group.data.related_groups.length) }]} /> : <Loading rows={3} />}
              </Panel>
              {d.data && <DetectorPanel d={d.data} />}
              <History id={a.id} />
            </div>
          </div>
        </>
      );
    }}</Query>
  );
}

/* ---------------------------------------------------------------- correlation */

type Group = Schemas["GroupOut"];
const GROUP_COLUMNS: Column<Group>[] = [
  { key: "severity", header: "Severity", sort: "severity", className: "w-24", cell: (g) => <SeverityTag severity={g.severity} /> },
  { key: "type", header: "Activity", cell: (g) => (g.source === "model" ? <ClassTag name={g.detection_type} /> : <span className="text-ink">{g.detection_type}</span>) },
  { key: "path", header: "Hosts", cell: (g) => <Path src={g.src_ip} dst={g.dst_ip} /> }, { key: "source", header: "Source", cell: (g) => <SourceTag source={g.source} />, from: "md" },
  { key: "alerts", header: "Alerts", align: "right", sort: "alert_count", cell: (g) => <span className="text-ink">{count(g.alert_count)}</span> },
  { key: "span", header: "Duration", align: "right", cell: (g) => (g.first_occurrence === g.last_occurrence ? "–" : between(g.first_occurrence, g.last_occurrence)), from: "xl" },
  { key: "last", header: "Last seen (UTC)", sort: "last_occurrence", cell: (g) => <Time at={g.last_occurrence} className="text-xs" />, from: "lg" },
];

export function GroupList() {
  const url = useUrlState();
  const names = useNames();
  const paging = usePaging(url, { sort: "last_occurrence" });
  const address = wholeAddress(url.get("address"));
  const list = useGet("/api/v1/alert-groups", { params: { query: { ...paging, severity: url.get("severity") as Severity, source: url.get("source") as Source, status: url.get("status") as "new" | undefined, capture_id: url.get("capture"), session_id: url.get("session"), address: address.value } } });
  return (
    <>
      <PageHeader title="Attack Correlation" description="Alerts of the same kind, between the same hosts and close in time form one group. Groups that share a host are shown as related, but are never merged." />
      <Panel title="Alert groups" flush actions={<FilterBar url={url} keys={["address", "severity", "source", "status", "capture", "session"]}>
        <FilterText url={url} name="address" placeholder="IP address" className="w-40" /><FilterSelect url={url} name="severity" all="All severities" options={SEVERITY_OPTIONS} /><FilterSelect url={url} name="source" all="All sources" options={SOURCE_OPTIONS} /><FilterSelect url={url} name="status" all="Any status" options={optionsOf(ALERT_STATUSES, (s) => `With ${humanise(s).toLowerCase()} alerts`)} /><FilterSelect url={url} name="capture" all="All captures" options={names.captures.map((c) => ({ value: c.id, label: c.name }))} /></FilterBar>}>
        <PagedTable label="Alert groups" query={list} url={url} paging={paging} columns={GROUP_COLUMNS} rowKey={(g) => g.id} href={(g) => `/correlation/${g.id}`} noun="groups" empty={<Empty title="No alert group" />} />
      </Panel>
    </>
  );
}

/** Related groups on one time axis: the order of activities is visible, without claiming that one caused the other. */
function ActivityLanes({ groups, current }: { groups: Group[]; current: string }) {
  const from = Math.min(...groups.map((g) => Date.parse(g.first_occurrence)));
  const to = Math.max(...groups.map((g) => Date.parse(g.last_occurrence)));
  const span = Math.max(to - from, 1000);
  const x = (t: string) => ((Date.parse(t) - from) / span) * 100;
  return (
    <div>
      <div className="mb-2 flex justify-between pl-44 text-xs text-dim num"><span>{time(new Date(from).toISOString())}</span><span>{time(new Date(to).toISOString())}</span></div>
      <ul className="space-y-1.5">
        {[...groups].sort((a, b) => Date.parse(a.first_occurrence) - Date.parse(b.first_occurrence)).map((g) => (
          <li key={g.id} className="flex items-center gap-3">
            <Link href={`/correlation/${g.id}`} className={g.id === current ? "w-41 shrink-0 truncate text-sm font-medium text-ink" : "w-41 shrink-0 truncate text-sm text-soft hover:text-accent"}>{g.detection_type}</Link>
            <span className="relative h-6 flex-1 rounded-sm bg-base"><span className="absolute top-1 h-4 min-w-1.5 rounded-sm" title={`${g.title}, ${count(g.alert_count)} alerts`} style={{ left: `min(${x(g.first_occurrence)}%, calc(100% - 6px))`, width: `${x(g.last_occurrence) - x(g.first_occurrence)}%`, background: SOURCES[g.source]?.color, opacity: g.id === current ? 1 : 0.6 }} /></span>
            <span className="w-20 shrink-0 text-right text-xs text-dim num">{count(g.alert_count)} {g.alert_count === 1 ? "alert" : "alerts"}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function GroupDetail() {
  const { id } = useParams<{ id: string }>();
  const url = useUrlState();
  const paging = usePaging(url, { sort: "occurred_at", size: 25 });
  const q = useGet("/api/v1/alert-groups/{group_id}", { params: { path: { group_id: id } } });
  const alerts = useGet("/api/v1/alerts", { params: { query: { ...paging, group_id: id } } });
  useCrumb(q.data?.title);
  return (
    <Query query={q} rows={8}>{(g) => (
      <>
        <PageHeader title={g.title} meta={<><SeverityTag severity={g.severity} /><SourceTag source={g.source} /><span>{count(g.alert_count)} alerts</span><span>{time(g.first_occurrence)} to {time(g.last_occurrence)} UTC</span></>}
          actions={<><StatusActions statuses={Object.keys(g.alerts_by_status)} change={(status, note) => unwrap(api().POST("/api/v1/alert-groups/{group_id}/status", { params: { path: { group_id: g.id } }, body: { status, note } }))} />{alerts.data && <CaseButton variant="primary" label={alerts.data.total > alerts.data.items.length ? `Investigate ${alerts.data.items.length} shown` : "Investigate"} targets={alerts.data.items.map((a) => ({ kind: "alert", id: a.id }))} suggestedTitle={g.title} suggestedSeverity={g.severity} />}</>} />
        <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-[minmax(0,1fr)_23rem]">
          <Panel title="Related activity in time" description="Groups of the same capture or session that share a host. Order is not proof of cause"><ActivityLanes groups={[g, ...g.related_groups]} current={g.id} /></Panel>
          <Panel title="This group"><Facts items={[{ label: "From", value: <Address ip={g.src_ip} /> }, { label: "To", value: <Address ip={g.dst_ip} /> }, ...entries(g.alerts_by_status).map(([s, n]) => ({ label: humanise(s), value: count(n) }))]} />
            <div className="mt-3 flex flex-wrap gap-2"><Button asChild size="sm"><Link href={query("/topology", { capture: g.session_id ? null : g.capture_id, session: g.session_id, address: g.src_ip })}><Network />Topology</Link></Button><Button asChild size="sm"><Link href={query("/timeline", { address: g.src_ip })}>Timeline</Link></Button></div></Panel>
        </div>
        <Panel title="Alerts of this group" flush><PagedTable label="Alerts of this group" query={alerts} url={url} paging={paging} columns={ALERT_COLUMNS} rowKey={(a) => a.id} href={(a) => `/alerts/${a.id}`} noun="alerts" /></Panel>
        {g.related_groups.length > 0 && <Panel title="Related groups" flush><Table label="Related groups" columns={GROUP_COLUMNS} rows={g.related_groups} rowKey={(r) => r.id} href={(r) => `/correlation/${r.id}`} /></Panel>}
      </>
    )}</Query>
  );
}
