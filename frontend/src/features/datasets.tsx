"use client";

import { Archive, ArchiveRestore, CircleCheck, CircleX, Play, RefreshCw, Trash2 } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { Chart, ChartPanel } from "@/components/charts/chart";
import { barHeight, bars, correlation } from "@/components/charts/options";
import { PagedTable, Pager, Table, type Column } from "@/components/data-table";
import { StatusTag, TextLink, Time } from "@/components/domain";
import { FilterBar, FilterSelect, FilterText } from "@/components/filters";
import { useCrumb } from "@/components/shell/shell";
import { Button } from "@/components/ui/button";
import { Badge, CopyText, Empty, Facts, Metric, MetricRow, Notice, PageHeader, Panel, Query, Tabs } from "@/components/ui/display";
import { CheckField, Field, SearchInput, Select } from "@/components/ui/form";
import { Confirm, Dialog } from "@/components/ui/overlay";
import { JobStatus, QuantileStrip, ReportButton, UploadZone } from "@/components/workflow";
import { api, unwrap, useAction, useGet, type Schemas } from "@/lib/api";
import { classColor } from "@/lib/domain";
import { bytes, count, humanise, number, percent } from "@/lib/format";
import { isActive, usePaging, useUrlState } from "@/lib/hooks";
import type { Counts } from "@/lib/shapes";

import { RUN_COLUMNS } from "./file-analysis";

type Dataset = Schemas["DatasetOut"];

const KINDS: Record<string, string> = { primary: "Training dataset", uploaded: "Upload", registered: "Registered file" };

const COLUMNS: Column<Dataset>[] = [
  { key: "name", header: "Dataset", sort: "name", cell: (d) => <span className="block truncate font-medium text-ink">{d.name}</span> },
  { key: "kind", header: "Kind", cell: (d) => <Badge tone={d.kind === "primary" ? "accent" : "neutral"}>{KINDS[d.kind] ?? humanise(d.kind)}</Badge>, from: "md" },
  { key: "status", header: "Status", cell: (d) => <StatusTag status={d.current.status} /> },
  { key: "rows", header: "Rows", align: "right", cell: (d) => count(d.current.row_count) },
  { key: "columns", header: "Columns", align: "right", cell: (d) => count(d.current.column_count), from: "lg" },
  { key: "format", header: "Format", cell: (d) => d.current.file.format.toUpperCase(), from: "lg" },
  { key: "size", header: "Size", align: "right", cell: (d) => bytes(d.current.file.size_bytes), from: "md" },
  { key: "created", header: "Added (UTC)", sort: "created_at", cell: (d) => <Time at={d.created_at} className="text-xs" />, from: "xl" },
];

export function DatasetList() {
  const url = useUrlState();
  const router = useRouter();
  const paging = usePaging(url, { sort: "created_at" });
  const list = useGet("/api/v1/datasets", {
    params: { query: { ...paging, kind: url.get("kind") as "uploaded" | undefined, status: url.get("status") as "ready" | undefined, format: url.get("format") as "csv" | undefined, search: url.get("search"), archived: url.flag("archived") } },
  }, { refetchInterval: (q) => (q.state.data?.items.some((d) => isActive(d.current.status)) ? 2000 : false) });
  return (
    <>
      <PageHeader title="Datasets" description="Inspect CSV and Parquet files, check whether they fit a model, and score them. Uploaded files are analysed, never used for training." />
      <Panel title="Upload a file">
        <UploadZone<Schemas["DatasetAccepted"]> path="/api/v1/datasets/uploads" accept={[".csv", ".parquet"]} title="Drop a CSV or Parquet file here" fields={[{ name: "name", label: "Name", placeholder: "The file name is used when empty" }, { name: "description", label: "Description" }]}
          onDone={(r) => router.push(`/datasets/${r.dataset.id}`)}>
          One table of network flows, for example a CICFlowMeter export. The server checks the content, counts every row and profiles each column.
        </UploadZone>
      </Panel>
      <Panel title="All datasets" flush actions={
        <FilterBar url={url} keys={["search", "kind", "status", "format", "archived"]}>
          <FilterText url={url} name="search" placeholder="Search by name" className="w-48" />
          <FilterSelect url={url} name="kind" all="All kinds" options={Object.entries(KINDS).map(([value, label]) => ({ value, label }))} />
          <FilterSelect url={url} name="format" all="All formats" options={[{ value: "csv", label: "CSV" }, { value: "parquet", label: "Parquet" }]} />
          <CheckField label="Archived" checked={url.flag("archived")} onCheckedChange={(v) => url.set({ archived: v === true })} />
        </FilterBar>}>
        <PagedTable label="Datasets" columns={COLUMNS} query={list} url={url} paging={paging} rowKey={(d) => d.id} href={(d) => `/datasets/${d.id}`} noun="datasets"
          empty={<Empty title={url.active(["search", "kind", "format"]) ? "No dataset matches these filters" : url.flag("archived") ? "Nothing is archived" : "No datasets yet"}>Upload a file above to start.</Empty>} />
      </Panel>
    </>
  );
}

/* ---------------------------------------------------------------- one dataset */

interface ColumnProfile { name: string; type: string; min?: number | null; max?: number | null; mean?: number | null; std?: number | null; zeros?: number; missing: number; infinite?: number; negatives?: number; constant?: boolean; quantiles?: Record<"p1" | "p5" | "p25" | "p50" | "p75" | "p95" | "p99", number> | null; distinct?: number }
interface Profile {
  row_count: number; column_count: number; missing_values: number; infinite_values: number; warnings: string[]; columns: ColumnProfile[];
  labels: Record<string, { distinct: number; truncated: boolean; distribution: { value: string; count: number; share: number }[] }>;
  duplicates: { distinct_rows: number; largest_group: number; redundant_rows: number; repeated_groups: number } | null;
  correlations: { matrix: (number | null)[][]; columns: string[]; high_pairs: { a: string; b: string; r: number }[]; high_threshold: number; omitted_columns: string[]; method: string } | null;
  accuracy: { exact: string[]; sample_rows: number; exact_from_all_rows: string[]; duplicates_method: string };
}
interface CompatibilityReport {
  compatible: boolean; schema: { id: string; name: string; version: number }; matched_features: number; required_features: number; missing_columns: string[]; unexpected_columns: string[]; ordering_matches: boolean;
  errors: { code: string; column: string; similar_columns?: string[] }[]; notes: { code: string; column: string; valid_range?: [number | null, number | null] }[]; units: { verified: boolean; message: string };
}

const isNumeric = (c: ColumnProfile) => c.quantiles != null;

function Overview({ profile, dataset }: { profile: Profile; dataset: Dataset }) {
  const [label, setLabel] = useState(Object.keys(profile.labels)[0]);
  const chosen = profile.labels[label];
  const duplicates = profile.duplicates;
  const constant = profile.columns.filter((c) => c.constant);
  return (
    <div className="space-y-5">
      <MetricRow>
        <Metric label="Rows" value={count(profile.row_count)} note="All rows were read" />
        <Metric label="Columns" value={count(profile.column_count)} note={`${count(profile.columns.filter(isNumeric).length)} numeric`} />
        <Metric label="Missing values" value={count(profile.missing_values)} note={percent(profile.missing_values / Math.max(1, profile.row_count * profile.column_count), 2)} />
        <Metric label="Infinite values" value={count(profile.infinite_values)} note="Counted separately" />
        <Metric label="Repeated rows" value={count(duplicates?.redundant_rows)} note={duplicates ? percent(duplicates.redundant_rows / Math.max(1, profile.row_count), 2) : undefined} />
        <Metric label="Constant columns" value={count(constant.length)} note={constant[0]?.name ?? "None"} />
      </MetricRow>
      {profile.warnings.length > 0 && <Notice kind="warn" title={profile.warnings.length === 1 ? "Data quality warning" : `${profile.warnings.length} data quality warnings`}><ul className="list-disc space-y-0.5 pl-4">{profile.warnings.map((w) => <li key={w}>{w}</li>)}</ul></Notice>}
      <div className="grid gap-5 xl:grid-cols-3">
        <ChartPanel className="xl:col-span-2" title="Class distribution" description={chosen ? `${count(chosen.distinct)} different values in ${label}${chosen.truncated ? ", the most frequent are shown" : ""}` : undefined}
          actions={Object.keys(profile.labels).length > 1 && <Select aria-label="Label column" className="w-40" value={label} onChange={setLabel} options={Object.keys(profile.labels).map((l) => ({ value: l, label: l }))} />}
          empty={!chosen ? <Empty title="No label column">No column name was recognised as a label. The file can still be scored, but the predictions cannot be checked.</Empty> : undefined}
          table={chosen && { columns: ["Value", "Rows", "Share"], rows: chosen.distribution.map((d) => [d.value, d.count, percent(d.share, 2)]) }}>
          {chosen && <div tabIndex={0} className="max-h-[30rem] overflow-y-auto"><Chart label={`Rows per value of ${label}`} height={barHeight(chosen.distribution.length)} option={bars(chosen.distribution.map((d) => ({ name: d.value, value: d.count, color: classColor(d.value), note: percent(d.share, 2) })))} /></div>}
        </ChartPanel>
        <Panel title="File">
          <Facts items={[
            { label: "Original name", value: dataset.current.file.original_filename }, { label: "Format", value: dataset.current.file.format.toUpperCase() }, { label: "Size", value: bytes(dataset.current.file.size_bytes) },
            { label: "SHA-256", value: <CopyText text={dataset.current.file.sha256}>{dataset.current.file.sha256.slice(0, 16)}…</CopyText> }, { label: "Version", value: dataset.current.version }, { label: "Added", value: <Time at={dataset.created_at} /> },
            ...Object.entries(dataset.provenance).filter(([k, v]) => k !== "original_filename" && typeof v === "string").map(([k, v]) => ({ label: humanise(k), value: String(v) })),
          ]} />
          <p className="mt-4 text-xs text-dim">Exact values from all rows: {profile.accuracy.exact.map((e) => humanise(e).toLowerCase()).join(", ")}. {profile.accuracy.sample_rows < profile.row_count ? `Other statistics use a sample of ${count(profile.accuracy.sample_rows)} rows.` : "Other statistics use all rows as well."}</p>
        </Panel>
      </div>
    </div>
  );
}

const COLUMN_TABLE: Column<ColumnProfile>[] = [
  { key: "name", header: "Column", cell: (c) => <span className="text-ink">{c.name}{c.constant && <Badge tone="warn" className="ml-2">Constant</Badge>}</span> },
  { key: "type", header: "Type", cell: (c) => <span className="text-xs">{c.type}</span> },
  { key: "missing", header: "Missing", align: "right", cell: (c) => <span className={c.missing ? "text-medium" : ""}>{count(c.missing)}</span> },
  { key: "infinite", header: "Infinite", align: "right", cell: (c) => <span className={c.infinite ? "text-medium" : ""}>{count(c.infinite)}</span>, from: "lg" },
  { key: "zeros", header: "Zeros", align: "right", cell: (c) => count(c.zeros), from: "xl" },
  { key: "negatives", header: "Negative", align: "right", cell: (c) => count(c.negatives), from: "2xl" },
  { key: "min", header: "Minimum", align: "right", cell: (c) => number(c.min), from: "lg" },
  { key: "mean", header: "Mean", align: "right", cell: (c) => number(c.mean), from: "md" },
  { key: "std", header: "Std. deviation", align: "right", cell: (c) => number(c.std), from: "xl" },
  { key: "max", header: "Maximum", align: "right", cell: (c) => number(c.max), from: "lg" },
  { key: "distribution", header: "Distribution, p1 to p99", className: "min-w-40", cell: (c) => (c.quantiles ? <QuantileStrip q={{ low: c.quantiles.p1, q1: c.quantiles.p25, median: c.quantiles.p50, q3: c.quantiles.p75, high: c.quantiles.p99 }} /> : <span className="text-xs text-dim">Not numeric</span>) },
];

function Columns({ profile }: { profile: Profile }) {
  const [text, setText] = useState("");
  const rows = profile.columns.filter((c) => c.name.toLowerCase().includes(text.toLowerCase()));
  return (
    <Panel title="Columns" description="Line: 1st to 99th percentile. Box: middle half of the rows. Tick: median" flush actions={<SearchInput aria-label="Find a column" placeholder="Find a column" value={text} onChange={setText} className="w-56" />}>
      <Table label="Column statistics" columns={COLUMN_TABLE} rows={rows} rowKey={(c) => c.name} empty={<Empty title="No column has this name" />} />
    </Panel>
  );
}

function Correlations({ profile }: { profile: Profile }) {
  const c = profile.correlations;
  if (!c || c.columns.length < 2) return <Panel><Empty title="No correlations">Correlations need at least two numeric columns that vary.</Empty></Panel>;
  return (
    <div className="grid gap-5 2xl:grid-cols-3">
      <ChartPanel className="2xl:col-span-2" title="Correlation between columns" description={`Pearson correlation of ${c.columns.length} columns${c.omitted_columns.length ? `. ${c.omitted_columns.length} columns without variation are left out` : ""}`}>
        <Chart label="Correlation matrix" height={Math.min(900, 180 + c.columns.length * 13)} option={correlation(c.columns, c.matrix)} />
      </ChartPanel>
      <Panel title="Strongly related pairs" description={`Absolute correlation of ${c.high_threshold} or more: one column adds little to the other`} flush>
        <div tabIndex={0} className="max-h-[56rem] overflow-y-auto">
          <Table label="Strongly related columns" rows={c.high_pairs} rowKey={(p) => `${p.a}|${p.b}`} empty={<Empty title="No pair is this strongly related" />}
            columns={[{ key: "a", header: "Columns", cell: (p) => <><span className="block text-ink">{p.a}</span><span className="block text-xs text-dim">{p.b}</span></> }, { key: "r", header: "Correlation", align: "right", cell: (p) => number(p.r) }]} />
        </div>
      </Panel>
    </div>
  );
}

function Preview({ id }: { id: string }) {
  const url = useUrlState();
  const page = url.int("row_page", 1);
  const limit = 25;
  const preview = useGet("/api/v1/datasets/{dataset_id}/preview", { params: { path: { dataset_id: id }, query: { offset: (page - 1) * limit, limit } } });
  return (
    <Panel title="Rows" description="As stored in the file" flush>
      <Query query={preview}>{(d) => (
        <>
          <div tabIndex={0} className="max-h-[38rem] overflow-auto">
            <table className="text-xs">
              <thead className="sticky top-0 z-10 bg-base"><tr><th className="sticky left-0 bg-base px-3 py-2 text-right font-medium text-dim">Row</th>{d.columns.map((c) => <th key={c} scope="col" className="whitespace-nowrap border-b px-3 py-2 text-left font-medium text-dim">{c}</th>)}</tr></thead>
              <tbody>{d.rows.map((row, i) => (
                <tr key={i} className="border-b border-line/60 hover:bg-raised/60"><td className="sticky left-0 bg-card px-3 py-1.5 text-right text-dim num">{count(d.offset + i)}</td>
                  {d.columns.map((c) => { const v = (row as Record<string, unknown>)[c]; return <td key={c} className="whitespace-nowrap px-3 py-1.5 text-soft num">{v === null || v === undefined ? <span className="text-medium">missing</span> : typeof v === "number" ? number(v, 8) : String(v)}</td>; })}
                </tr>))}
              </tbody>
            </table>
          </div>
          {d.row_count != null && <Pager page={page} pages={Math.ceil(d.row_count / limit)} total={d.row_count} size={limit} noun="rows" onPage={(p) => url.set({ row_page: p }, { keepPage: true })} />}
        </>
      )}</Query>
    </Panel>
  );
}

const PROBLEMS: Record<string, string> = { missing_column: "Column is missing", wrong_type: "Column has the wrong type", values_outside_valid_range: "Some values are outside the valid range. They are treated as missing", duplicate_column: "Column occurs twice" };

function CompatibilityCard({ item, name }: { item: Schemas["CompatibilityOut"]; name: string }) {
  const r = item.report as unknown as CompatibilityReport;
  return (
    <Panel title={<span className="flex items-center gap-2">{item.compatible ? <CircleCheck className="size-4 text-good" aria-hidden /> : <CircleX className="size-4 text-critical" aria-hidden />}{name}</span>} actions={<Badge tone={item.compatible ? "good" : "bad"}>{item.compatible ? "Compatible" : "Not compatible"}</Badge>}>
      <p className="text-sm text-soft">{item.compatible
        ? `All ${count(r.required_features)} required features are present, so models with this schema can score the file.`
        : `${count(r.matched_features)} of ${count(r.required_features)} required features are present. Models with this schema cannot score the file, because missing features are never invented.`}</p>
      {r.missing_columns.length > 0 && <div className="mt-3"><p className="text-xs font-medium text-dim">Missing columns</p><ul className="mt-1.5 flex flex-wrap gap-1.5">{r.missing_columns.map((c) => <li key={c}><Badge tone="bad">{c}</Badge></li>)}</ul></div>}
      {r.errors.filter((e) => e.code !== "missing_column" || e.similar_columns?.length).length > 0 && <ul className="mt-3 space-y-1 text-sm text-soft">{r.errors.filter((e) => e.code !== "missing_column" || e.similar_columns?.length).map((e, i) => <li key={i}>{PROBLEMS[e.code] ?? humanise(e.code)}: <b className="font-medium text-ink">{e.column}</b>{e.similar_columns?.length ? `. Similar names in the file: ${e.similar_columns.join(", ")}` : ""}</li>)}</ul>}
      {r.notes.length > 0 && <ul className="mt-3 space-y-1 text-xs text-dim">{r.notes.map((n, i) => <li key={i}>{n.column}: {PROBLEMS[n.code] ?? humanise(n.code)}{n.valid_range ? ` (${n.valid_range[0] ?? "no minimum"} to ${n.valid_range[1] ?? "no maximum"})` : ""}</li>)}</ul>}
      {r.unexpected_columns.length > 0 && <p className="mt-3 text-xs text-dim">Columns that the models do not use: {r.unexpected_columns.join(", ")}</p>}
      <p className="mt-3 text-xs text-dim">{r.units.message}</p>
    </Panel>
  );
}

function Compatibility({ id }: { id: string }) {
  const results = useGet("/api/v1/datasets/{dataset_id}/compatibility", { params: { path: { dataset_id: id } } });
  const schemas = useGet("/api/v1/feature-schemas", { params: { query: { page_size: 100 } } });
  const check = useAction(
    async () => { for (const s of schemas.data?.items ?? []) await api().POST("/api/v1/datasets/{dataset_id}/compatibility", { params: { path: { dataset_id: id }, query: {} }, body: { feature_schema_id: s.id } }); },
    { refresh: ["/datasets"], success: "Compatibility checked" },
  );
  const names = useMemo(() => Object.fromEntries((schemas.data?.items ?? []).map((s) => [s.id, `${humanise(s.name)} v${s.version}`])), [schemas.data]);
  const latest = useMemo(() => {
    const seen = new Map<string, Schemas["CompatibilityOut"]>();
    for (const r of [...(results.data ?? [])].sort((a, b) => b.created_at.localeCompare(a.created_at))) if (!seen.has(r.feature_schema_id)) seen.set(r.feature_schema_id, r);
    return [...seen.values()];
  }, [results.data]);
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3"><p className="max-w-2xl text-sm text-dim">A model can only score a file that contains every feature it was trained on. The check compares names, types and value ranges.</p>
        <Button onClick={() => check.mutate()} busy={check.isPending} disabled={!schemas.data?.items.length}><RefreshCw />{latest.length ? "Check again" : "Check compatibility"}</Button></div>
      <Query query={results}>{() => latest.length ? <div className="grid items-start gap-5 xl:grid-cols-2">{latest.map((r) => <CompatibilityCard key={r.id} item={r} name={names[r.feature_schema_id] ?? "Feature schema"} />)}</div> : <Panel><Empty title="Not checked yet">Run the check to see which models can score this file.</Empty></Panel>}</Query>
    </div>
  );
}

export function ScoreDialog({ dataset, open, onOpenChange }: { dataset: Dataset; open: boolean; onOpenChange: (o: boolean) => void }) {
  const router = useRouter();
  const [model, setModel] = useState("");
  const [anomaly, setAnomaly] = useState(true);
  const [label, setLabel] = useState("");
  const models = useGet("/api/v1/ml/models", { params: { query: { registered: true, page_size: 100 } } }, { enabled: open });
  const profile = useGet<"/api/v1/datasets/{dataset_id}/profile", { profile: Profile }>("/api/v1/datasets/{dataset_id}/profile", { params: { path: { dataset_id: dataset.id } } }, { enabled: open, retry: false });
  const labels = Object.keys(profile.data?.profile.labels ?? {});
  const run = useAction(() => unwrap(api().POST("/api/v1/inference/datasets", { body: { dataset_id: dataset.id, model_version_id: model || null, anomaly, label_column: label || null } })), { refresh: ["/inference", "/jobs", "/analytics"], onSuccess: (r) => router.push(`/analysis/${r.id}`) });
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={`Score ${dataset.name}`} description="Predictions are stored with the model version. The model itself does not change."
      footer={<><Button onClick={() => onOpenChange(false)}>Cancel</Button><Button variant="primary" busy={run.isPending} onClick={() => run.mutate()}><Play />Start scoring</Button></>}>
      <div className="space-y-4">
        <Field label="Model">{(p) => <Select {...p} value={model} onChange={setModel} clearable="Deployed flow classifier" options={(models.data?.items ?? []).filter((m) => m.kind !== "anomaly").map((m) => ({ value: m.id, label: `${m.name} v${m.version}`, hint: `${humanise(m.target)} target, ${m.feature_set} features${m.active_slots.length ? ", deployed" : ""}` }))} />}</Field>
        <Field label="Label column" hint="With true labels, the result includes accuracy, recall and a confusion matrix.">{(p) => <Select {...p} value={label} onChange={setLabel} clearable="No labels" options={labels.map((l) => ({ value: l, label: l }))} />}</Field>
        <CheckField label="Also run the anomaly detector" hint="Scores unusual rows separately. It is not an attack probability." checked={anomaly} onCheckedChange={(v) => setAnomaly(v === true)} />
      </div>
    </Dialog>
  );
}

function Analyses({ dataset, onScore }: { dataset: Dataset; onScore: () => void }) {
  const runs = useGet("/api/v1/inference/runs", { params: { query: { source: "dataset", page_size: 100 } } });
  const versions = useGet("/api/v1/datasets/{dataset_id}/versions", { params: { path: { dataset_id: dataset.id } } });
  const jobs = useGet("/api/v1/jobs", { params: { query: { dataset_id: dataset.id, page_size: 50 } } });
  const ids = new Set(versions.data?.map((v) => v.id));
  const mine = runs.data?.items.filter((r) => r.dataset_version_id && ids.has(r.dataset_version_id));
  return (
    <div className="space-y-5">
      <Panel title="Scoring runs" flush><Table label="Scoring runs" columns={RUN_COLUMNS.filter((c) => c.key !== "file")} rows={versions.data && mine} rowKey={(r) => r.id} href={(r) => `/analysis/${r.id}`} empty={<Empty title="This file has not been scored" action={<Button variant="primary" onClick={onScore}><Play />Score with a model</Button>} />} /></Panel>
      <div className="grid gap-5 xl:grid-cols-2">
        <Panel title="Processing history" flush>
          <Table label="Processing history" rows={jobs.data?.items} rowKey={(j) => j.id} empty={<Empty title="No background work for this dataset" />}
            columns={[{ key: "type", header: "Work", cell: (j) => <span className="text-ink">{humanise(j.type)}</span> }, { key: "status", header: "Status", cell: (j) => <StatusTag status={j.status} /> }, { key: "message", header: "Detail", cell: (j) => <span className="block truncate text-xs">{j.error_message ?? j.progress_message ?? ""}</span>, from: "lg" }, { key: "at", header: "Finished (UTC)", cell: (j) => <Time at={j.completed_at} className="text-xs" /> }]} />
        </Panel>
        <Panel title="File versions" description="A new version never replaces an earlier one" flush>
          <Table label="File versions" rows={versions.data} rowKey={(v) => v.id} columns={[{ key: "v", header: "Version", cell: (v) => `v${v.version}` }, { key: "file", header: "File", cell: (v) => <span className="block truncate text-ink">{v.file.original_filename}</span> }, { key: "rows", header: "Rows", align: "right", cell: (v) => count(v.row_count) }, { key: "status", header: "Status", cell: (v) => <StatusTag status={v.status} /> }]} />
        </Panel>
      </div>
    </div>
  );
}

function Splits({ id }: { id: string }) {
  const splits = useGet("/api/v1/datasets/{dataset_id}/splits", { params: { path: { dataset_id: id } } });
  return (
    <div className="space-y-5">
      <Query query={splits}>{(list) => list.length === 0 ? <Panel><Empty title="No training split">Only the training dataset is split. Uploaded files are never trained on.</Empty></Panel> : <>{list.map((s) => {
        const total = s.train_rows + s.validation_rows + s.test_rows;
        return (
          <Panel key={s.id} title={`${humanise(s.strategy)} split`} description={`Seed ${s.seed}`}>
            <MetricRow className="sm:grid-cols-3 xl:grid-cols-3">
              <Metric label="Training rows" value={count(s.train_rows)} note={percent(s.train_rows / total)} /><Metric label="Validation rows" value={count(s.validation_rows)} note={`${percent(s.validation_rows / total)}, used to choose settings`} /><Metric label="Test rows" value={count(s.test_rows)} note={`${percent(s.test_rows / total)}, scored once per registered model`} />
            </MetricRow>
            <div className="mt-4 grid gap-x-10 gap-y-4 xl:grid-cols-2">{Object.entries(s.summary as Record<string, unknown>).filter(([, v]) => v && typeof v === "object" && !Array.isArray(v) && Object.values(v as object).every((x) => typeof x === "number")).slice(0, 6).map(([k, v]) => <div key={k}><p className="text-xs font-medium text-dim">{humanise(k)}</p><Facts items={Object.entries(v as Counts).slice(0, 12).map(([name, n]) => ({ label: name, value: count(n) }))} /></div>)}</div>
            <p className="mt-3 text-xs text-dim">Split <span className="font-mono">{s.id}</span></p>
          </Panel>
        );
      })}</>}</Query>
    </div>
  );
}

export function DatasetDetail() {
  const { id } = useParams<{ id: string }>();
  const url = useUrlState();
  const router = useRouter();
  const [score, setScore] = useState(false);
  const dataset = useGet("/api/v1/datasets/{dataset_id}", { params: { path: { dataset_id: id } } }, { refetchInterval: (q) => (q.state.data && isActive(q.state.data.current.status) ? 1500 : false) });
  const ready = dataset.data?.current.status === "ready";
  const profile = useGet<"/api/v1/datasets/{dataset_id}/profile", { profile: Profile }>("/api/v1/datasets/{dataset_id}/profile", { params: { path: { dataset_id: id } } }, { enabled: ready, retry: false });
  const jobs = useGet("/api/v1/jobs", { params: { query: { dataset_id: id, page_size: 1 } } }, { refetchInterval: ready ? false : 1500 });
  const archive = useAction(() => api().POST(dataset.data?.archived_at ? "/api/v1/datasets/{dataset_id}/restore" : "/api/v1/datasets/{dataset_id}/archive", { params: { path: { dataset_id: id } } }), { refresh: ["/datasets"], success: dataset.data?.archived_at ? "Dataset restored" : "Dataset archived" });
  const remove = useAction(() => api().DELETE("/api/v1/datasets/{dataset_id}", { params: { path: { dataset_id: id } } }), { refresh: ["/datasets"], success: "Dataset deleted", onSuccess: () => router.push("/datasets") });
  useCrumb(dataset.data?.name);

  return (
    <Query query={dataset} rows={8}>{(d) => (
      <>
        <PageHeader title={d.name} description={d.description} meta={<><Badge tone={d.kind === "primary" ? "accent" : "neutral"}>{KINDS[d.kind] ?? d.kind}</Badge><StatusTag status={d.archived_at ? "archived" : d.current.status} /><span>{bytes(d.current.file.size_bytes)} {d.current.file.format.toUpperCase()}</span><span>Added <Time at={d.created_at} /> UTC</span></>}
          actions={<>
            {d.kind !== "primary" && <Button variant="primary" disabled={!ready} onClick={() => setScore(true)}><Play />Score with a model</Button>}
            <ReportButton kind="dataset_profile" recordId={d.current.id} disabled={!ready} />
            {d.kind !== "primary" && <Button onClick={() => archive.mutate()} busy={archive.isPending}>{d.archived_at ? <ArchiveRestore /> : <Archive />}{d.archived_at ? "Restore" : "Archive"}</Button>}
            {d.kind !== "primary" && <Confirm title={`Delete ${d.name}?`} action="Delete dataset" onConfirm={() => remove.mutate()} trigger={<Button variant="danger" size="icon" aria-label="Delete dataset" busy={remove.isPending}>{!remove.isPending && <Trash2 />}</Button>}><p>The stored file, its profile and its scoring runs are removed. The server refuses this while an investigation, a report or an incident still needs them.</p></Confirm>}
          </>} />
        <ScoreDialog dataset={d} open={score} onOpenChange={setScore} />
        {isActive(d.current.status) && <JobStatus id={jobs.data?.items[0]?.id} title="Reading and profiling the file" onEnd={() => { void dataset.refetch(); void profile.refetch(); }} />}
        {d.current.status === "failed" ? <Notice kind="error" title="This file could not be processed">{d.current.status_message}</Notice> : (
          <Tabs value={url.get("tab") ?? "overview"} onChange={(tab) => url.set({ tab, row_page: null })} items={[
            { value: "overview", label: "Overview", content: ready ? <Query query={profile}>{(p) => <Overview profile={p.profile} dataset={d} />}</Query> : <Panel><Empty title="The profile is being prepared">Every row is read once. The page updates by itself.</Empty></Panel> },
            { value: "preview", label: "Preview", content: <Preview id={id} /> },
            { value: "columns", label: "Columns", count: d.current.column_count, content: <Query query={profile}>{(p) => <Columns profile={p.profile} />}</Query>, hidden: !ready },
            { value: "correlations", label: "Correlations", content: <Query query={profile}>{(p) => <Correlations profile={p.profile} />}</Query>, hidden: !ready },
            { value: "compatibility", label: "Model compatibility", content: <Compatibility id={id} />, hidden: !ready },
            { value: "splits", label: "Training split", content: <Splits id={id} />, hidden: d.kind !== "primary" },
            { value: "history", label: "Scoring and history", content: <Analyses dataset={d} onScore={() => setScore(true)} /> },
          ]} />
        )}
        {d.kind === "primary" && <p className="text-xs text-dim">This is the only dataset that models are trained on. <TextLink href="/training">Configure a training run</TextLink></p>}
      </>
    )}</Query>
  );
}

