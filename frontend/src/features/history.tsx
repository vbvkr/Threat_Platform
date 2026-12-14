"use client";

import { ArrowRight, GitCompareArrows, History } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { Chart, ChartPanel, type TableView } from "@/components/charts/chart";
import { bars, barHeight, byteAxis, heat, timeSeries, type Series } from "@/components/charts/options";
import { PagedTable, Pager, Table, type Column } from "@/components/data-table";
import { ClassTag, SeverityTag, SourceTag, StatusTag, TextLink, Time } from "@/components/domain";
import { FilterBar, FilterSelect, TimeRange } from "@/components/filters";

import { useCrumb } from "@/components/shell/shell";
import { Button } from "@/components/ui/button";
import { Badge, CopyText, Empty, Facts, Failure, Metric, MetricRow, Notice, PageHeader, Panel, Query, Segmented, Skeleton, Tabs } from "@/components/ui/display";
import { Field, Input, Select } from "@/components/ui/form";
import { Dialog } from "@/components/ui/overlay";
import { CaseButton, JobStatus, ReportButton } from "@/components/workflow";
import { api, problems, unwrap, useAction, useGet, useInvalidate, type Schemas } from "@/lib/api";
import { optionsOf, SERIES, SEVERITIES, SOURCES } from "@/lib/domain";
import { compact, count, entries, humanise, percent, time } from "@/lib/format";
import { isActive, usePaging, useTimeRange, useUrlState, type UrlState } from "@/lib/hooks";
import type { CaseStatistics, ComparisonResult, DetectionStatistics, ModelObservations, Trends, ValidationBrief } from "@/lib/shapes";

import { alertSeries, atText, byName, classSeries, STEP } from "./command-centre";
import { RUN_COLUMNS, useNames } from "./file-analysis";

/* ---------------------------------------------------------------- analytics */

const tableOf = (series: Series[], format: (v: number) => string = count): TableView => {
  const times = [...new Set(series.flatMap((s) => s.points.map(([t]) => t)))].sort((a, b) => a - b);
  const values = series.map((s) => new Map(s.points.map(([t, v]) => [t, v] as const)));
  return { columns: ["Time (UTC)", ...series.map((s) => s.name)], rows: times.map((t) => [atText(new Date(t).toISOString()), ...values.map((m) => (m.has(t) && m.get(t) != null ? format(m.get(t)!) : "0"))]) };
};

function Trend({ title, description, series, step, kind = "bar", format }: { title: string; description?: string; series: Series[] | undefined; step?: number; kind?: "bar" | "area"; format?: (v: number) => string }) {
  return (
    <ChartPanel title={title} description={description} empty={series && !series.some((s) => s.points.length) ? "No record in this time range" : undefined} table={series && tableOf(series, format)}>
      {series ? <Chart label={title} height={250} option={timeSeries(series, { kind, step, format: format ?? compact, zoom: true })} /> : <Skeleton className="h-62" />}
    </ChartPanel>
  );
}

function useWindow(url: UrlState) {
  const range = useTimeRange(url);
  return { time_from: range.time_from, time_to: range.time_to, origin: url.get("origin") as "capture" | undefined, source: url.get("source") as "model" | undefined, severity: url.get("severity") as "low" | undefined };
}

function TrafficHistory({ url }: { url: UrlState }) {
  const trends = useGet<"/api/v1/analytics/trends", Trends>("/api/v1/analytics/trends", { params: { query: { ...useWindow(url), interval: (url.get("interval") as "hour" | undefined) ?? "auto" } } });
  const t = trends.data;
  const step = t && STEP[t.interval];
  const line = (name: string, value: (r: Trends["traffic"][number]) => number, color: string) => t && [{ name, color, points: t.traffic.map((r) => [Date.parse(r.at), value(r)] as [number, number]) }];
  if (trends.error) return <Panel><Failure error={trends.error} retry={() => trends.refetch()} /></Panel>;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3"><p className="max-w-3xl text-sm text-dim">{t?.counting_rules}</p>
        <Segmented label="Interval" value={url.get("interval") ?? "auto"} onChange={(interval) => url.set({ interval: interval === "auto" ? null : interval })} options={[{ value: "auto", label: "Automatic" }, { value: "hour", label: "Hour" }, { value: "day", label: "Day" }, { value: "week", label: "Week" }]} /></div>
      <Trend title="Predicted classes over time" description={t && `Flows per ${t.interval}. Predictions, not confirmed attacks`} series={t && classSeries(t)} step={step} />
      <div className="grid gap-5 xl:grid-cols-2">
        <Trend title="Flows" description={t && `Per ${t.interval}`} series={line("Flows", (r) => r.flows, SERIES[0])} step={step} /><Trend title="Volume" description={t && `Bytes per ${t.interval}`} series={line("Volume", (r) => r.wire_bytes, SERIES[5])} step={step} format={byteAxis} />
        <Trend title="Unusual flows" description="Flagged by the anomaly detector. Unusual is not the same as malicious" series={t && [{ name: "Unusual flows", color: SERIES[1], points: t.anomalies.map((r) => [Date.parse(r.at), r.flagged]) }]} step={step} /><Trend title="New alerts" series={t && alertSeries(t)} step={step} />
      </div>
    </div>
  );
}

function DetectionHistory({ url }: { url: UrlState }) {
  const window = useWindow(url);
  const statistics = useGet<"/api/v1/analytics/detections", DetectionStatistics>("/api/v1/analytics/detections", { params: { query: window } });
  const trends = useGet<"/api/v1/analytics/trends", Trends>("/api/v1/analytics/trends", { params: { query: { ...window, interval: "auto" } } });
  const t = trends.data;
  const s = statistics.data;
  if (statistics.error) return <Panel><Failure error={statistics.error} retry={() => statistics.refetch()} /></Panel>;
  const types = new Map<string, number>();
  for (const f of s?.frequency ?? []) types.set(f.detection_type, (types.get(f.detection_type) ?? 0) + f.count);
  const top = [...types].sort((a, b) => b[1] - a[1]).slice(0, 12);
  return (
    <div className="space-y-5">
      <Trend title="Detections by source" description={t && `Per ${t.interval}`} step={t && STEP[t.interval]} series={t && [...byName(t.detections, (d) => d.source, (d) => d.count)].map(([source, points]) => ({ name: SOURCES[source]?.label ?? source, color: SOURCES[source]?.color ?? SERIES[0], points: [...points.reduce((m, [at, v]) => m.set(at, (m.get(at) ?? 0) + v), new Map<number, number>())] }))} />
      <div className="grid gap-5 xl:grid-cols-2">
        <ChartPanel title="Most frequent detections" empty={s && !top.length ? "No detection in this time range" : undefined} table={{ columns: ["Detection", "Count"], rows: top.map(([n, v]) => [humanise(n), count(v)]) }}>{s ? <Chart label="Most frequent detections" height={barHeight(top.length)} option={bars(top.map(([name, value]) => ({ name: humanise(name), value })))} /> : <Skeleton className="h-60" />}</ChartPanel>
        <Panel title="Decisions per source" description="How analysts closed the alerts of each detector" flush>{s ? <Table label="Alert status per source" rows={Object.entries(s.alert_status_by_source)} rowKey={([k]) => k} empty={<Empty title="No alert in this time range" />} columns={[{ key: "source", header: "Source", cell: ([k]) => <SourceTag source={k} /> }, ...["new", "acknowledged", "investigating", "resolved", "false_positive"].map((x) => ({ key: x, header: humanise(x), align: "right" as const, cell: ([, c]: [string, Record<string, number>]) => count(c[x] ?? 0) }))]} /> : <Skeleton className="m-4 h-40" />}</Panel>
      </div>
      <Panel title="Detection types" flush>{s ? <div tabIndex={0} className="max-h-[28rem] overflow-y-auto"><Table label="Detection types" rows={s.frequency} rowKey={(f) => `${f.source}${f.detection_type}${f.severity}`} empty={<Empty title="No detection in this time range" />} columns={[
        { key: "type", header: "Type", cell: (f) => <span className="text-ink">{humanise(f.detection_type)}</span> }, { key: "source", header: "Source", cell: (f) => <SourceTag source={f.source} /> }, { key: "severity", header: "Severity", cell: (f) => <SeverityTag severity={f.severity} /> },
        { key: "count", header: "Detections", align: "right", cell: (f) => count(f.count) }, { key: "first", header: "First (UTC)", cell: (f) => <Time at={f.first} className="text-xs" />, from: "lg" }, { key: "last", header: "Last (UTC)", cell: (f) => <Time at={f.last} className="text-xs" />, from: "lg" }]} /></div> : <Skeleton className="m-4 h-40" />}</Panel>
    </div>
  );
}

function ModelHistory({ url }: { url: UrlState }) {
  const models = useGet<"/api/v1/analytics/models", ModelObservations>("/api/v1/analytics/models", { params: { query: useWindow(url) } });
  const validations = useGet<"/api/v1/analytics/validations", { note: string; runs: ValidationBrief[] }>("/api/v1/analytics/validations");
  return (
    <div className="space-y-5">
      <Query query={models}>{(m) => (
        <Panel title="Models on captured traffic" description={m.note} flush><Table label="Models on captured traffic" rows={m.operational} rowKey={(r) => r.model_version_id} href={(r) => `/models/${r.model_version_id}`} empty={<Empty title="No prediction in this time range" />} columns={[
          { key: "name", header: "Model", cell: (r) => <span className="font-medium text-ink">{r.name} v{r.version}</span> }, { key: "flows", header: "Flows scored", align: "right", cell: (r) => count(r.flows) }, { key: "bad", header: "Predicted attacks", align: "right", cell: (r) => `${count(r.predicted_malicious)} (${percent(r.flows ? r.predicted_malicious / r.flows : 0, 1)})` },
          { key: "confidence", header: "Mean confidence", align: "right", cell: (r) => percent(r.mean_confidence, 1), from: "md" }, { key: "low", header: "Low confidence", align: "right", cell: (r) => count(r.low_confidence), from: "md" }, { key: "verdicts", header: "Analyst decisions", cell: (r) => entries(r.analyst_verdicts).map(([k, v]) => `${humanise(k)} ${v}`).join(", ") || <span className="text-dim">None yet</span>, from: "lg" }]} /></Panel>
      )}</Query>
      <Query query={validations}>{(v) => (
        <Panel title="Validation runs" description={v.note} flush actions={<Button asChild size="sm" variant="ghost"><Link href="/validation">Validation Lab<ArrowRight /></Link></Button>}><Table label="Validation runs" rows={v.runs} rowKey={(r) => r.id} href={(r) => `/validation/${r.id}`} empty={<Empty title="No validation run yet" />} columns={[
          { key: "name", header: "Run", cell: (r) => <span className="text-ink">{r.name}</span> }, { key: "kind", header: "Source", cell: (r) => humanise(r.kind) }, { key: "best", header: "Best detection rate", align: "right", cell: (r) => percent(Math.max(...r.candidates.map((c) => c.attack_detection.recall ?? 0)), 1) }, { key: "at", header: "Completed (UTC)", cell: (r) => <Time at={r.completed_at} className="text-xs" />, from: "md" }]} /></Panel>
      )}</Query>
    </div>
  );
}

function RunHistory() {
  const url = useUrlState();
  const names = useNames();
  const paging = usePaging(url, { sort: "created_at" });
  const source = url.get("kind") as "dataset" | "capture" | undefined;
  const runs = useGet("/api/v1/inference/runs", { params: { query: { ...paging, source, model_version_id: url.get("model") } } });
  const columns: typeof RUN_COLUMNS = [
    { key: "source", header: "Source", cell: (r) => <Badge>{humanise(r.source)}</Badge> },
    { key: "record", header: "Record", cell: (r) => <span className="block truncate text-ink">{r.capture_id ? (names.capture(r.capture_id)?.name ?? "Capture") : r.dataset_version_id ? (names.dataset(r.dataset_version_id)?.name ?? "Earlier file version") : "Single records"}</span> },
    ...RUN_COLUMNS.filter((c) => c.key !== "file"),
  ];
  return (
    <Panel title="Scoring runs" description="Every run keeps its model, feature schema and result. A new run never replaces an earlier one" flush actions={<FilterBar url={url} keys={["kind", "model"]}><FilterSelect url={url} name="kind" all="All sources" options={optionsOf(["dataset", "capture", "reanalysis", "live", "replay"], humanise)} /><FilterSelect url={url} name="model" all="All models" options={names.models.filter((m) => m.kind !== "anomaly").map((m) => ({ value: m.id, label: `${m.name} v${m.version}` }))} /></FilterBar>}>
      <PagedTable label="Scoring runs" query={runs} url={url} paging={paging} columns={columns} rowKey={(r) => r.id} noun="runs" href={(r) => (r.source === "dataset" || (r.dataset_version_id && r.source !== "reanalysis") ? `/analysis/${r.id}` : r.session_id ? `/monitoring/${r.session_id}` : r.capture_id ? `/captures/${r.capture_id}` : undefined)} empty={<Empty title="No run matches" />} />
    </Panel>
  );
}

export function HistoryPage() {
  const url = useUrlState();
  const cases = useGet<"/api/v1/analytics/cases", Record<"investigations" | "incidents", CaseStatistics>>("/api/v1/analytics/cases", { params: { query: { time_from: useWindow(url).time_from, time_to: useWindow(url).time_to } } as never });
  const tab = url.get("tab") ?? "traffic";
  return (
    <>
      <PageHeader title="Historical Analysis" description="Stored traffic, predictions, detections and decisions over time. Replays and tests are not counted." actions={<Button asChild><Link href="/reanalysis"><History />Re-analysis</Link></Button>} />
      {tab !== "runs" && <FilterBar url={url} keys={["range", "from", "to", "origin", "source", "severity"]}><TimeRange url={url} /><FilterSelect url={url} name="origin" all="Captures and live" options={[{ value: "capture", label: "Captures" }, { value: "live", label: "Live monitoring" }]} /><FilterSelect url={url} name="source" all="All detectors" options={optionsOf(Object.keys(SOURCES), (s) => SOURCES[s].label)} /><FilterSelect url={url} name="severity" all="All severities" options={optionsOf(SEVERITIES, humanise)} /></FilterBar>}
      <Tabs value={tab} onChange={(t) => url.set({ tab: t, sort: null, order: null })} items={[
        { value: "traffic", label: "Traffic and predictions", content: <TrafficHistory url={url} /> }, { value: "detections", label: "Detections and alerts", content: <DetectionHistory url={url} /> },
        { value: "models", label: "Models and validations", content: <ModelHistory url={url} /> }, { value: "runs", label: "Scoring runs", content: <RunHistory /> },
      ]} actions={cases.data && <span className="hidden text-xs text-dim lg:inline"><TextLink href="/investigations">Investigations: {count(cases.data.investigations.total)}</TextLink><TextLink href="/incidents" className="ml-4">Incidents: {count(cases.data.incidents.total)}</TextLink></span>} />
    </>
  );
}

/* ---------------------------------------------------------------- re-analysis */

type Analysis = Schemas["ReanalysisSummary"];

function NewAnalysis({ open, onOpenChange, start }: { open: boolean; onOpenChange: (o: boolean) => void; start: { capture?: string; dataset?: string; run?: string } }) {
  const router = useRouter();
  const names = useNames();
  const [source, setSource] = useState(start.dataset ? `dataset:${start.dataset}` : start.capture ? `capture:${start.capture}` : "");
  const [run, setRun] = useState(start.run ?? "");
  const [model, setModel] = useState("");
  const [name, setName] = useState("");
  const [kind, id] = source.split(":");
  const runs = useGet("/api/v1/inference/runs", { params: { query: { source: kind as "capture", status: "completed", page_size: 200 } } }, { enabled: open && Boolean(id) });
  const usable = runs.data?.items.filter((r) => (kind === "capture" ? r.capture_id === id && !r.session_id : r.dataset_version_id === id)) ?? [];
  const baseline = usable.find((r) => r.id === run) ?? usable.at(-1);
  const models = names.models.filter((m) => m.kind !== "anomaly" && (kind === "capture" ? m.feature_set === "capture" : true));
  const save = useAction(() => unwrap(api().POST("/api/v1/historical-analyses", { body: { capture_id: kind === "capture" ? id : null, dataset_version_id: kind === "dataset" ? id : null, baseline_run_id: baseline?.id ?? null, model_version_id: model || null, name: name.trim() || null } })), { quiet: true, refresh: ["/historical-analyses", "/jobs"], onSuccess: (a) => { onOpenChange(false); router.push(`/reanalysis/${a.id}`); } });
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="New re-analysis" description="Scores stored records again with a chosen model. Earlier results stay as they are" footer={<><Button onClick={() => onOpenChange(false)}>Cancel</Button><Button variant="primary" disabled={!baseline} busy={save.isPending} onClick={() => save.mutate()}><GitCompareArrows />Start</Button></>}>
      <div className="space-y-4">
        <Field label="Stored records" required>{(p) => <Select {...p} value={source} onChange={(v) => { setSource(v); setRun(""); setModel(""); }} options={[...names.captures.filter((c) => c.status === "ready" || c.status === "completed").map((c) => ({ value: `capture:${c.id}`, label: c.name, hint: "Packet capture" })), ...names.datasets.filter((d) => d.kind !== "primary").map((d) => ({ value: `dataset:${d.current.id}`, label: d.name, hint: "File" }))]} />}</Field>
        {id && runs.data && !usable.length && <Notice kind="warn" title="This source has no completed predictions">Score it first. A re-analysis is always compared with an earlier result.</Notice>}
        {usable.length > 0 && <Field label="Compare with">{(p) => <Select {...p} value={baseline?.id ?? ""} onChange={setRun} options={usable.map((r) => ({ value: r.id, label: `${names.model(r.model_version_id) ?? "Model"}, ${time(r.created_at)}` }))} />}</Field>}
        {usable.length > 0 && <Field label="Model" hint={kind === "capture" ? "Packets cannot provide every feature of the training data, so only models trained on the capture features are listed." : "The server checks that the file has the features the model needs."}>{(p) => <Select {...p} value={model} clearable="The same model again" onChange={(v) => setModel(v ?? "")} options={models.map((m) => ({ value: m.id, label: `${m.name} v${m.version}`, hint: humanise(m.target) }))} />}</Field>}
        <Field label="Name">{(p) => <Input {...p} value={name} maxLength={200} placeholder="Chosen from the model and source" onChange={(e) => setName(e.target.value)} />}</Field>
        {save.error && <Notice kind="error" title={save.error.message}>{problems(save.error).map((t) => <p key={t}>{t}</p>)}</Notice>}
      </div>
    </Dialog>
  );
}

export function ReanalysisList() {
  const url = useUrlState();
  const names = useNames();
  const start = { capture: url.get("capture"), dataset: url.get("dataset"), run: url.get("run") };
  const [open, setOpen] = useState(Boolean(start.capture || start.dataset));
  const paging = usePaging(url, { sort: "created_at" });
  const list = useGet("/api/v1/historical-analyses", { params: { query: { ...paging, capture_id: start.capture, dataset_version_id: start.dataset } } }, { refetchInterval: (q) => (q.state.data?.items.some((a) => isActive(a.status)) ? 2000 : false) });
  const columns: Column<Analysis>[] = [
    { key: "name", header: "Analysis", cell: (a) => <span className="block truncate font-medium text-ink">{a.name}</span> }, { key: "source", header: "Records", cell: (a) => (a.capture_id ? names.capture(a.capture_id)?.name : names.dataset(a.dataset_version_id)?.name) ?? "Earlier version", from: "md" },
    { key: "model", header: "Model", cell: (a) => names.model(a.model_version_id) ?? "…", from: "lg" }, { key: "status", header: "Status", cell: (a) => <StatusTag status={a.status} /> }, { key: "at", header: "Started (UTC)", sort: "created_at", cell: (a) => <Time at={a.created_at} className="text-xs" />, from: "lg" },
  ];
  return (
    <>
      <PageHeader title="Re-analysis" description="Score stored captures and files again with the same or another model, and compare the predictions record by record." actions={<Button variant="primary" onClick={() => setOpen(true)}><GitCompareArrows />New re-analysis</Button>} />
      <Panel title="Analyses" flush actions={(start.capture || start.dataset) && <Button size="sm" variant="ghost" onClick={() => url.set({ capture: null, dataset: null, run: null })}>Show all sources</Button>}>
        <PagedTable label="Analyses" query={list} url={url} paging={paging} columns={columns} rowKey={(a) => a.id} href={(a) => `/reanalysis/${a.id}`} noun="analyses" empty={<Empty title="No re-analysis yet" action={<Button onClick={() => setOpen(true)}>Start one</Button>}>You need a capture or a file that was already scored.</Empty>} />
      </Panel>
      {open && <NewAnalysis open onOpenChange={setOpen} start={start} />}
    </>
  );
}

interface Change { flow_id?: number; row?: number; baseline_predicted: string; baseline_confidence: number; new_predicted: string; new_confidence: number }

function Changes({ id, runs }: { id: string; runs: { before: string; after?: string | null } }) {
  const url = useUrlState();
  const router = useRouter();
  const limit = 50;
  const page = url.int("page", 1);
  const rows = useGet<"/api/v1/historical-analyses/{analysis_id}/changes", { total: number; rows: Change[] }>("/api/v1/historical-analyses/{analysis_id}/changes", { params: { path: { analysis_id: id }, query: { offset: (page - 1) * limit, limit } } });
  const open = useAction((row: number) => unwrap(api().POST("/api/v1/inference/runs/{run_id}/rows/{row}", { params: { path: { run_id: runs.after ?? runs.before, row } } })), { onSuccess: (p) => router.push(`/predictions/${p.id}`) });
  return (
    <Panel title="Changed predictions" description="Records whose predicted class differs between the two runs" flush><Query query={rows}>{(d) => <>
      <Table label="Changed predictions" rows={d.rows} rowKey={(r) => r.flow_id ?? r.row ?? 0} stale={rows.isPlaceholderData || open.isPending} onRow={(r) => (r.flow_id != null ? router.push(`/flows/${r.flow_id}`) : open.mutate(r.row!))} empty={<Empty title="No prediction changed" />} columns={[
        { key: "record", header: "Record", cell: (r) => <span className="num">{r.flow_id != null ? `Flow ${r.flow_id}` : `Row ${count(r.row)}`}</span> }, { key: "before", header: "Before", cell: (r) => <ClassTag name={r.baseline_predicted} confidence={r.baseline_confidence} /> }, { key: "after", header: "After", cell: (r) => <ClassTag name={r.new_predicted} confidence={r.new_confidence} /> }]} />
      {d.total > 0 && <Pager page={page} pages={Math.ceil(d.total / limit)} total={d.total} size={limit} noun="changes" onPage={(p) => url.set({ page: p })} />}
    </>}</Query></Panel>
  );
}

function Comparison({ c }: { c: ComparisonResult }) {
  const from = [...new Set(c.transitions.map((t) => t.from))].sort();
  const to = [...new Set(c.transitions.map((t) => t.to))].sort();
  const cells = from.map((f) => to.map((t) => c.transitions.filter((x) => x.from === f && x.to === t).reduce((a, x) => a + x.records, 0)));
  const max = Math.max(1, ...c.transitions.map((t) => t.records));
  return (
    <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-[minmax(0,1fr)_22rem]">
      <ChartPanel title="Earlier and new predictions" description="Rows: earlier prediction. Columns: new prediction. Cells off the diagonal changed" table={{ columns: ["Before", "After", "Records"], rows: c.transitions.map((t) => [t.from, t.to, count(t.records)]) }}>
        <Chart label="Earlier and new predictions" height={Math.max(200, from.length * 44 + 70)} option={heat(from, to, cells, { format: count, max })} />
      </ChartPanel>
      <Panel title="Basis of the comparison"><Facts items={[
        { label: "Compared at", value: humanise(c.level) }, { label: "Same model", value: c.same_model ? "Yes" : "No" }, { label: "Same feature schema", value: c.same_feature_schema ? "Yes" : "No" },
        { label: "Mean confidence change", value: c.confidence.mean_change != null ? `${(c.confidence.mean_change * 100).toFixed(2)} points` : "–" }, { label: "Largest change", value: c.confidence.largest_change != null ? `${(c.confidence.largest_change * 100).toFixed(2)} points` : "–" }]} />
        <p className="mt-3 text-xs text-dim">{c.confidence.note}</p>{c.notes.map((n) => <p key={n} className="mt-2 text-xs text-soft">{n}</p>)}</Panel>
    </div>
  );
}

export function ReanalysisDetail() {
  const { id } = useParams<{ id: string }>();
  const names = useNames();
  const refresh = useInvalidate();
  const q = useGet<"/api/v1/historical-analyses/{analysis_id}", Omit<Schemas["ReanalysisOut"], "comparison"> & { comparison: ComparisonResult | null }>("/api/v1/historical-analyses/{analysis_id}", { params: { path: { analysis_id: id } } }, { refetchInterval: (x) => (isActive(x.state.data?.status) ? 1500 : false) });
  useCrumb(q.data?.name);
  return (
    <Query query={q} rows={8}>{(a) => {
      const c = a.comparison;
      const label = (m: ComparisonResult["baseline"]) => `${m.name} v${m.version}`;
      return (
        <>
          <PageHeader title={a.name} meta={<><StatusTag status={a.status} /><span>{a.capture_id ? <TextLink href={`/captures/${a.capture_id}`}>{names.capture(a.capture_id)?.name ?? "Capture"}</TextLink> : (names.dataset(a.dataset_version_id)?.name ?? "File version")}</span><span><Time at={a.created_at} /> UTC</span></>}
            actions={a.status === "completed" && <><CaseButton label="Use as evidence" evidence={{ kind: "reanalysis", id: a.id, title: a.name }} suggestedTitle={`Review of ${a.name}`} /><ReportButton kind="reanalysis" recordId={a.id} /></>} />
          {isActive(a.status) && <JobStatus id={a.job_id} title="Scoring the stored records" onEnd={() => void refresh("/historical-analyses", "/inference")} />}
          {a.error_message && <Notice kind="error" title="The analysis failed">{a.error_message}</Notice>}
          {c && <>
            <MetricRow className="sm:grid-cols-2 xl:grid-cols-4"><Metric label="Compared records" value={count(c.compared_records)} /><Metric label="Changed predictions" value={count(c.changed)} /><Metric label="Agreement" value={percent(c.agreement, 2)} note="Agreement is not accuracy" /><Metric label="Models" value={<span className="block truncate text-lg">{c.same_model ? "Same model" : "Different models"}</span>} note={c.same_model ? label(c.baseline) : `${label(c.baseline)} → ${label(c.candidate)}`} /></MetricRow>
            <Comparison c={c} /><Changes id={a.id} runs={{ before: a.baseline_run_id, after: a.run_id }} />
          </>}
          <Panel title="Stored configuration"><Facts columns={2} items={[
            { label: "Earlier model", value: c ? <TextLink href={`/models/${c.baseline.model_version_id}`}>{label(c.baseline)}</TextLink> : "–" }, { label: "New model", value: <TextLink href={`/models/${a.model_version_id}`}>{c ? label(c.candidate) : (names.model(a.model_version_id) ?? "Model")}</TextLink> },
            { label: "Feature schema", value: <CopyText text={a.feature_schema_id}>{a.feature_schema_id.slice(0, 18)}</CopyText> }, { label: "Source SHA-256", value: <CopyText text={a.source_sha256}>{a.source_sha256.slice(0, 18)}</CopyText> }, { label: "Earlier run", value: <CopyText text={a.baseline_run_id}>{a.baseline_run_id.slice(0, 8)}</CopyText> }, a.run_id ? { label: "New run", value: <CopyText text={a.run_id}>{a.run_id.slice(0, 8)}</CopyText> } : null]} />
            <details className="mt-3 text-sm"><summary className="cursor-pointer text-soft hover:text-ink">Preprocessing of the new model</summary><pre tabIndex={0} className="mt-2 max-h-72 overflow-auto rounded-md border bg-base p-3 font-mono text-xs text-soft">{JSON.stringify(a.preprocessing, null, 2)}</pre></details></Panel>
        </>
      );
    }}</Query>
  );
}
