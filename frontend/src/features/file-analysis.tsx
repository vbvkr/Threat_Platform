"use client";

import { Play } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { Chart, ChartPanel } from "@/components/charts/chart";
import { barHeight, bars, histogram } from "@/components/charts/options";
import { Pager, PagedTable, Table, type Column } from "@/components/data-table";
import { ClassTag, StatusTag, TextLink, Time } from "@/components/domain";
import { FilterBar, FilterSelect } from "@/components/filters";
import { useCrumb } from "@/components/shell/shell";
import { Button } from "@/components/ui/button";
import { Badge, Empty, Facts, Metric, MetricRow, Notice, PageHeader, Panel, Query, Tabs } from "@/components/ui/display";
import { Field, Select } from "@/components/ui/form";
import { Dialog } from "@/components/ui/overlay";
import { DownloadButton, JobStatus } from "@/components/workflow";
import { api, unwrap, useAction, useGet, type Schemas } from "@/lib/api";
import { classColor, optionsOf, SERIES } from "@/lib/domain";
import { between, count, entries, number, percent, score } from "@/lib/format";
import { isActive, usePaging, useUrlState } from "@/lib/hooks";
import type { Counts, Histogram } from "@/lib/shapes";

import { ScoreDialog } from "./datasets";
import { EvaluationView, INDEPENDENCE, type Metrics } from "./evaluation";

type Run = Schemas["InferenceRunOut"];
interface RunSummary {
  predicted_classes?: Counts; confidence_histogram?: Histogram; imputed_values?: Counts; inference_seconds?: number; mean_latency_ms_per_row?: number; label_column?: string; anomalies?: { scored: number; flagged: number };
  evaluation?: { note: string; independence: string; evaluation_id: string; rows_with_known_labels: number; unknown_labels: Counts };
}
const summaryOf = (r: Run) => r.summary as RunSummary;
const attacksOf = (r: Run) => (summaryOf(r).predicted_classes ? entries(summaryOf(r).predicted_classes).reduce((n, [k, v]) => (k === "Benign" ? n : n + v), 0) : null);

/** Names for ids in lists. The lists are short because only registered models and stored files occur. */
export function useNames() {
  const models = useGet("/api/v1/ml/models", { params: { query: { page_size: 200 } } }, { staleTime: 60_000 });
  const datasets = useGet("/api/v1/datasets", { params: { query: { page_size: 200 } } }, { staleTime: 30_000 });
  const captures = useGet("/api/v1/captures", { params: { query: { page_size: 200 } } }, { staleTime: 30_000 });
  const model = (id: string | null | undefined) => { const m = models.data?.items.find((x) => x.id === id); return m ? `${m.name} v${m.version}` : undefined; };
  const dataset = (versionId: string | null | undefined) => datasets.data?.items.find((d) => d.current.id === versionId);
  const capture = (id: string | null | undefined) => captures.data?.items.find((c) => c.id === id);
  return { model, dataset, capture, models: models.data?.items ?? [], datasets: datasets.data?.items ?? [], captures: captures.data?.items ?? [] };
}

function ModelName({ id }: { id: string }) {
  const { model } = useNames();
  return <span className="block truncate">{model(id) ?? "…"}</span>;
}
function FileName({ id }: { id: string | null }) {
  const { dataset } = useNames();
  return <span className="block truncate font-medium text-ink">{dataset(id)?.name ?? "Earlier file version"}</span>;
}

export const RUN_COLUMNS: Column<Run>[] = [
  { key: "file", header: "File", cell: (r) => <FileName id={r.dataset_version_id} /> },
  { key: "model", header: "Model", cell: (r) => <ModelName id={r.model_version_id} /> },
  { key: "status", header: "Status", cell: (r) => <StatusTag status={r.status} /> },
  { key: "rows", header: "Rows", align: "right", sort: "row_count", cell: (r) => count(r.row_count) },
  { key: "attacks", header: "Predicted attacks", align: "right", cell: (r) => count(attacksOf(r)), from: "md" },
  { key: "anomalies", header: "Anomalies", align: "right", cell: (r) => count(summaryOf(r).anomalies?.flagged), from: "lg" },
  { key: "at", header: "Started (UTC)", sort: "created_at", cell: (r) => <Time at={r.created_at} className="text-xs" />, from: "lg" },
];

export function AnalysisList() {
  const url = useUrlState();
  const [open, setOpen] = useState(false);
  const [file, setFile] = useState("");
  const names = useNames();
  const usable = names.datasets.filter((d) => d.kind !== "primary" && d.current.status === "ready");
  const chosen = usable.find((d) => d.id === file);
  const paging = usePaging(url, { sort: "created_at" });
  const runs = useGet("/api/v1/inference/runs", { params: { query: { ...paging, source: "dataset", status: url.get("status") as "failed" | undefined, model_version_id: url.get("model") } } }, { refetchInterval: (q) => (q.state.data?.items.some((r) => isActive(r.status)) ? 2000 : false) });
  return (
    <>
      <PageHeader title="File Analysis" description="Predictions for the rows of CSV and Parquet files. Rows of these files have no addresses, so they never create alerts or hosts." actions={<Button variant="primary" onClick={() => setOpen(true)}><Play />Score a file</Button>} />
      <Panel flush title="Scoring runs" actions={<FilterBar url={url} keys={["status", "model"]}>
        <FilterSelect url={url} name="model" all="All models" options={names.models.filter((m) => m.kind !== "anomaly").map((m) => ({ value: m.id, label: `${m.name} v${m.version}` }))} />
        <FilterSelect url={url} name="status" all="All statuses" options={optionsOf(["completed", "running", "failed", "cancelled"], (s) => s[0].toUpperCase() + s.slice(1))} /></FilterBar>}>
        <PagedTable label="Scoring runs" columns={RUN_COLUMNS} query={runs} url={url} paging={paging} rowKey={(r) => r.id} href={(r) => `/analysis/${r.id}`} noun="runs"
          empty={<Empty title="No file has been scored" action={<Button asChild><Link href="/datasets">Upload a file</Link></Button>}>Upload a CSV or Parquet file, check that it fits a model, and score it.</Empty>} />
      </Panel>
      <Dialog open={open && !chosen} onOpenChange={setOpen} title="Score a file" description="Choose one of the uploaded files">
        {usable.length ? <Field label="File">{(p) => <Select {...p} value={file} onChange={setFile} options={usable.map((d) => ({ value: d.id, label: d.name, hint: `${count(d.current.row_count)} rows` }))} />}</Field> : <Empty title="No uploaded file is ready" action={<Button asChild><Link href="/datasets">Open datasets</Link></Button>} />}
      </Dialog>
      {chosen && <ScoreDialog dataset={chosen} open={open} onOpenChange={(o) => { setOpen(o); if (!o) setFile(""); }} />}
    </>
  );
}

type Row = { row: number; predicted: string; confidence: number; anomaly_score?: number | null; is_anomaly?: boolean | null } & Record<string, unknown>;

function Rows({ run }: { run: Run }) {
  const url = useUrlState();
  const router = useRouter();
  const limit = 50;
  const page = url.int("page", 1);
  const predicted = url.get("predicted");
  const rows = useGet<"/api/v1/inference/runs/{run_id}/rows", { total: number; rows: Row[] }>("/api/v1/inference/runs/{run_id}/rows", { params: { path: { run_id: run.id }, query: { offset: (page - 1) * limit, limit, predicted } } });
  const open = useAction((row: number) => unwrap(api().POST("/api/v1/inference/runs/{run_id}/rows/{row}", { params: { path: { run_id: run.id, row } } })), { onSuccess: (p) => router.push(`/predictions/${p.id}`) });
  const classes = entries(summaryOf(run).predicted_classes).map(([c]) => c);
  return (
    <Panel title="Scored rows" description="Open a row to explain its prediction" flush actions={<FilterBar><FilterSelect url={url} name="predicted" all="All classes" options={optionsOf(classes, (c) => c)} /></FilterBar>}>
      <Query query={rows}>{(d) => (
        <>
          <Table label="Scored rows" rows={d.rows} rowKey={(r) => r.row} onRow={(r) => open.mutate(r.row)} stale={rows.isPlaceholderData || open.isPending} empty={<Empty title="No row has this class" />}
            columns={[
              { key: "row", header: "Row", align: "right", className: "w-24", cell: (r) => count(r.row) }, { key: "predicted", header: "Predicted class", cell: (r) => <ClassTag name={r.predicted} /> },
              { key: "confidence", header: "Model confidence", align: "right", cell: (r) => percent(r.confidence, 1) },
              ...(run.anomaly_model_id ? [{ key: "score", header: "Anomaly score", align: "right" as const, cell: (r: Row) => number(r.anomaly_score) }, { key: "flag", header: "Anomaly", cell: (r: Row) => (r.is_anomaly ? <Badge tone="warn">Unusual</Badge> : <span className="text-dim">Usual</span>) }] : []),
            ]} />
          <Pager page={page} pages={Math.ceil(d.total / limit)} total={d.total} size={limit} noun="rows" onPage={(p) => url.set({ page: p })} />
        </>
      )}</Query>
    </Panel>
  );
}

export function AnalysisDetail() {
  const { id } = useParams<{ id: string }>();
  const url = useUrlState();
  const names = useNames();
  const run = useGet("/api/v1/inference/runs/{run_id}", { params: { path: { run_id: id } } }, { refetchInterval: (q) => (q.state.data && isActive(q.state.data.status) ? 1500 : false) });
  const evaluation = run.data && summaryOf(run.data).evaluation;
  const evaluations = useGet("/api/v1/ml/models/{model_id}/evaluations", { params: { path: { model_id: run.data?.model_version_id ?? "" }, query: { subset: "dataset" } } }, { enabled: Boolean(evaluation?.evaluation_id) });
  const metrics = evaluations.data?.find((e) => e.id === evaluation?.evaluation_id)?.metrics as Metrics | undefined;
  const dataset = names.dataset(run.data?.dataset_version_id);
  useCrumb(dataset ? `Scoring of ${dataset.name}` : undefined);
  return (
    <Query query={run} rows={8}>{(r) => {
      const s = summaryOf(r);
      const classes = entries(s.predicted_classes);
      const attacks = attacksOf(r);
      const independence = evaluation && (INDEPENDENCE[evaluation.independence] ?? INDEPENDENCE.unknown);
      return (
        <>
          <PageHeader title={dataset ? `Scoring of ${dataset.name}` : "Scoring run"} meta={<><StatusTag status={r.status} /><TextLink href={`/models/${r.model_version_id}`}>{names.model(r.model_version_id) ?? "Model"}</TextLink>{dataset && <TextLink href={`/datasets/${dataset.id}`}>Open the dataset</TextLink>}<span><Time at={r.created_at} /> UTC</span></>}
            actions={<>{r.status === "completed" && <DownloadButton path={`/api/v1/inference/runs/${r.id}/download?format=csv`}>All predictions as CSV</DownloadButton>}{r.status === "completed" && <Button asChild><Link href={`/reanalysis?dataset=${r.dataset_version_id}&run=${r.id}`}>Compare with another model</Link></Button>}</>} />
          {isActive(r.status) && <JobStatus id={r.job_id} title="Scoring the file" onEnd={() => run.refetch()} />}
          {r.status === "failed" && <Notice kind="error" title="The file could not be scored">{r.error_message}</Notice>}
          {r.status === "cancelled" && <Notice kind="warn" title="This run was cancelled" />}
          {r.status === "completed" && (
            <>
              <MetricRow>
                <Metric label="Rows scored" value={count(r.row_count)} note={`${between(r.created_at, r.completed_at)} in total`} /><Metric label="Predicted normal" value={count(r.row_count - (attacks ?? 0))} note={percent(1 - (attacks ?? 0) / Math.max(1, r.row_count))} />
                <Metric label="Predicted attacks" value={count(attacks)} note="Predictions, not confirmed" /><Metric label="Anomalies" value={count(s.anomalies?.flagged)} note={s.anomalies ? `of ${count(s.anomalies.scored)} scored` : "Detector not used"} />
                <Metric label="Accuracy" value={score(metrics?.accuracy)} note={evaluation ? `${count(evaluation.rows_with_known_labels)} labelled rows` : "No labels given"} /><Metric label="Model time per row" value={s.mean_latency_ms_per_row != null ? `${number(s.mean_latency_ms_per_row, 3)} ms` : "–"} note="In batches" />
              </MetricRow>
              <Tabs value={url.get("tab") ?? "summary"} onChange={(tab) => url.set({ tab, predicted: null })} items={[
                { value: "summary", label: "Summary", content: (
                  <div className="grid items-start gap-5 xl:grid-cols-2">
                    <ChartPanel title="Predicted classes" table={{ columns: ["Class", "Rows"], rows: classes }}><Chart label="Rows per predicted class" height={barHeight(classes.length)} option={bars(classes.map(([name, value]) => ({ name, value, color: classColor(name), note: percent(value / r.row_count) })), { labelWidth: 100 })} onPick={(p) => url.set({ tab: "rows", predicted: classes[p.dataIndex][0] })} /></ChartPanel>
                    {s.confidence_histogram && <ChartPanel title="Model confidence" description="Rows per confidence interval" table={{ columns: ["From", "Rows"], rows: s.confidence_histogram.counts.map((n, i) => [percent(s.confidence_histogram!.edges[i], 0), n]) }}><Chart label="Distribution of model confidence" height={barHeight(classes.length)} option={histogram(s.confidence_histogram.edges, [{ name: "Rows", color: SERIES[0], counts: s.confidence_histogram.counts }], { format: (v) => percent(v, 0), name: "Confidence of the predicted class" })} /></ChartPanel>}
                    {entries(s.imputed_values).length > 0 && <Panel title="Replaced values" description="Missing or invalid values that the training median replaced"><Facts items={entries(s.imputed_values).map(([k, v]) => ({ label: k, value: count(v) }))} /></Panel>}
                  </div>
                ) },
                { value: "evaluation", label: "Evaluation", hidden: !evaluation, content: <div className="space-y-4">{evaluation && independence && <Notice kind={independence.tone === "warn" ? "warn" : "info"} title={`${independence.label} evaluation`}>{evaluation.note ?? independence.text}</Notice>}{metrics ? <EvaluationView metrics={metrics} /> : <Query query={evaluations}>{() => <Empty title="The evaluation is not stored any more" />}</Query>}</div> },
                { value: "rows", label: "Rows", count: r.row_count, content: <Rows run={r} /> },
              ]} />
            </>
          )}
        </>
      );
    }}</Query>
  );
}
