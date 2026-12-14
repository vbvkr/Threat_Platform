"use client";

import { GitCompareArrows, PackageCheck, Rocket, TestTubeDiagonal, Undo2 } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo, useState } from "react";

import { Chart, ChartPanel } from "@/components/charts/chart";
import { barHeight, bars, heat, histogram, timeSeries } from "@/components/charts/options";
import { PagedTable, Table, type Column } from "@/components/data-table";
import { StatusTag, TextLink, Time } from "@/components/domain";
import { FilterBar, FilterSelect } from "@/components/filters";
import { useCrumb } from "@/components/shell/shell";
import { Button } from "@/components/ui/button";
import { Badge, CopyText, Empty, Facts, Metric, MetricRow, Notice, PageHeader, Panel, Query, Segmented, Skeleton, Tabs } from "@/components/ui/display";
import { Field, Select } from "@/components/ui/form";
import { Confirm, Dialog, Tip } from "@/components/ui/overlay";
import { JobStatus, ReportButton } from "@/components/workflow";
import { api, unwrap, useAction, useGet, type Schemas } from "@/lib/api";
import { classColor, optionsOf, SERIES } from "@/lib/domain";
import { bytes, count, entries, humanise, number, percent, score, seconds } from "@/lib/format";
import { usePaging, useUrlState } from "@/lib/hooks";
import type { ClassMetrics, Counts, Histogram } from "@/lib/shapes";

import { EvaluationView, INDEPENDENCE, type Metrics } from "./evaluation";
import { GlobalExplanations } from "./explanations";
import { useSplits } from "./training";

type Model = Schemas["ModelSummary"];
export const SLOTS: Record<string, { label: string; use: string }> = {
  "flow-classifier": { label: "File classifier", use: "Scores CSV and Parquet files" },
  "flow-anomaly": { label: "File anomaly detector", use: "Finds unusual rows in files" },
  "capture-classifier": { label: "Traffic classifier", use: "Scores packet captures and live traffic" },
  "capture-anomaly": { label: "Traffic anomaly detector", use: "Finds unusual flows in captures and live traffic" },
};

/* ---------------------------------------------------------------- registry */

function DeploymentCard({ slot, deployment }: { slot: string; deployment: Schemas["DeploymentOut"] | null | undefined }) {
  const [open, setOpen] = useState(false);
  const history = useGet("/api/v1/ml/deployments/{slot}/history", { params: { path: { slot } } as never }, { enabled: open });
  const rollback = useAction(() => unwrap(api().POST("/api/v1/ml/deployments/{slot}/rollback", { params: { path: { slot } } as never })), { refresh: ["/ml", "/performance", "/analytics"], success: (d) => `${d.model.name} v${d.model.version} is active again` });
  const meta = SLOTS[slot];
  return (
    <div className="flex min-w-0 flex-col bg-card p-4">
      <p className="text-xs text-dim">{meta?.label ?? slot}</p>
      {deployment ? <TextLink href={`/models/${deployment.model.id}`} className="mt-1 truncate text-sm font-medium">{`${deployment.model.name} v${deployment.model.version}`}</TextLink> : <p className="mt-1 text-sm text-dim">Nothing deployed</p>}
      <p className="mt-0.5 flex-1 text-xs text-dim">{deployment ? <>Since <Time at={deployment.activated_at} /></> : meta?.use}</p>
      <div className="mt-3 flex gap-2">
        <Button size="sm" onClick={() => setOpen(true)}>History</Button>
        <Confirm title={`Roll back the ${(meta?.label ?? slot).toLowerCase()}?`} action="Roll back" danger={false} onConfirm={() => rollback.mutate()} trigger={<Button size="sm" variant="ghost" disabled={!deployment} busy={rollback.isPending}><Undo2 />Roll back</Button>}><p>The model that was active before becomes active again. New analyses use it from then on. Stored predictions keep the model version that made them.</p></Confirm>
      </div>
      <Dialog open={open} onOpenChange={setOpen} title={`${meta?.label ?? slot}: deployment history`} description={meta?.use}>
        <Query query={history}>{(h) => h.length ? <ol className="space-y-3">{h.map((d) => <li key={d.id} className="flex items-start justify-between gap-4 border-b pb-3 last:border-b-0"><div><TextLink href={`/models/${d.model.id}`}>{`${d.model.name} v${d.model.version}`}</TextLink><p className="text-xs text-dim"><Time at={d.activated_at} /> {d.deactivated_at ? <>to <Time at={d.deactivated_at} /></> : "until now"}</p></div><Badge tone={d.deactivated_at ? "neutral" : "good"}>{d.deactivated_at ? humanise(d.action) : "Active"}</Badge></li>)}</ol> : <Empty title="Never used" />}</Query>
      </Dialog>
    </div>
  );
}

const MODEL_COLUMNS: Column<Model>[] = [
  { key: "name", header: "Model", sort: "name", cell: (m) => <span className="font-medium text-ink">{m.name} <span className="font-normal text-dim">v{m.version}</span></span> },
  { key: "algorithm", header: "Algorithm", cell: (m) => humanise(m.algorithm), from: "md" },
  { key: "target", header: "Target", cell: (m) => humanise(m.target) },
  { key: "features", header: "Features", cell: (m) => humanise(m.feature_set), from: "lg" },
  { key: "status", header: "Status", cell: (m) => <StatusTag status={m.deployment_status} /> },
  { key: "slots", header: "Used for", cell: (m) => m.active_slots.map((s) => SLOTS[s]?.label ?? s).join(", "), from: "xl" },
  { key: "at", header: "Trained (UTC)", sort: "trained_at", cell: (m) => <Time at={m.trained_at} className="text-xs" />, from: "lg" },
];

export function Registry() {
  const url = useUrlState();
  const paging = usePaging(url, { sort: "trained_at" });
  const deployments = useGet("/api/v1/ml/deployments");
  const registered = url.get("registered");
  const models = useGet("/api/v1/ml/models", { params: { query: { ...paging, kind: url.get("kind") as "ensemble" | undefined, target: url.get("target") as "class" | undefined, feature_set: url.get("features") as "full" | undefined, registered: registered ? registered === "yes" : undefined } } });
  return (
    <>
      <PageHeader title="Model Registry" description="Versions are never overwritten. A registered model can be deployed, and every deployment can be rolled back." actions={<Button asChild><Link href="/comparison"><GitCompareArrows />Compare models</Link></Button>} />
      <section aria-label="Deployed models" className="grid gap-px overflow-hidden rounded-lg border bg-line sm:grid-cols-2 xl:grid-cols-4">
        {deployments.data ? Object.keys(SLOTS).map((s) => <DeploymentCard key={s} slot={s} deployment={deployments.data[s]} />) : Object.keys(SLOTS).map((s) => <Skeleton key={s} className="h-32 rounded-none" />)}
      </section>
      <Panel title="Models" flush actions={<FilterBar url={url} keys={["kind", "target", "features", "registered"]}>
        <FilterSelect url={url} name="kind" all="All kinds" options={[{ value: "classifier", label: "Classifiers" }, { value: "ensemble", label: "Ensembles" }, { value: "anomaly", label: "Anomaly detectors" }]} />
        <FilterSelect url={url} name="target" all="All targets" options={optionsOf(["class", "binary", "label", "anomaly"], humanise)} />
        <FilterSelect url={url} name="features" all="All features" options={optionsOf(["full", "capture"], humanise)} />
        <FilterSelect url={url} name="registered" all="All versions" options={[{ value: "yes", label: "Registered" }, { value: "no", label: "Candidates" }]} /></FilterBar>}>
        <PagedTable label="Models" columns={MODEL_COLUMNS} query={models} url={url} paging={paging} rowKey={(m) => m.id} href={(m) => `/models/${m.id}`} noun="models" empty={<Empty title="No model matches" action={<Button asChild><Link href="/training">Train a model</Link></Button>} />} />
      </Panel>
    </>
  );
}

/* ---------------------------------------------------------------- one model */

interface Performance {
  period_days: number; runs: number; rows: number; prediction_distribution: Counts; confidence_distribution: Histogram | null; detection_frequency: { date: string; rows: number; attacks: number }[]; mean_latency_ms_per_row: number | null;
  analyst_feedback: { counts: Counts; note: string }; evaluations: { id: string; subset: string; independence: string; rows: number; accuracy: number | null; macro_f1: number | null; roc_auc: number | null; benign_false_positive_rate: number | null; attack_detection_rate: number | null; created_at: string }[];
}

export function PerformanceView({ modelId }: { modelId: string }) {
  const [days, setDays] = useState("30");
  const q = useGet<"/api/v1/performance/models/{model_id}", Performance>("/api/v1/performance/models/{model_id}", { params: { path: { model_id: modelId }, query: { days: Number(days) } } });
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3"><p className="max-w-2xl text-sm text-dim">What the model predicted on real inputs. Without true labels this is behaviour, not accuracy.</p><Segmented label="Period" value={days} onChange={setDays} options={["7", "30", "90", "365"].map((d) => ({ value: d, label: `${d} days` }))} /></div>
      <Query query={q}>{(p) => {
        const classes = entries(p.prediction_distribution).filter(([, n]) => n);
        const feedback = entries(p.analyst_feedback.counts);
        return (
          <>
            <MetricRow className="xl:grid-cols-4"><Metric label="Scored records" value={count(p.rows)} note={`Last ${p.period_days} days`} /><Metric label="Scoring runs" value={count(p.runs)} /><Metric label="Predicted attacks" value={count(p.detection_frequency.reduce((n, d) => n + d.attacks, 0))} /><Metric label="Time per record" value={p.mean_latency_ms_per_row != null ? `${number(p.mean_latency_ms_per_row, 3)} ms` : "–"} note="In batches" /></MetricRow>
            <div className="grid items-start gap-5 xl:grid-cols-2">
              <ChartPanel title="Predicted classes" empty={!classes.length ? "Nothing was scored in this period" : undefined} table={{ columns: ["Class", "Records"], rows: classes }}><Chart label="Records per predicted class" height={Math.max(180, barHeight(classes.length))} option={bars(classes.map(([name, value]) => ({ name, value, color: classColor(name) })), { labelWidth: 100 })} /></ChartPanel>
              <ChartPanel title="Model confidence" empty={!p.confidence_distribution ? "No confidence values in this period" : undefined} table={p.confidence_distribution ? { columns: ["From", "Records"], rows: p.confidence_distribution.counts.map((n, i) => [percent(p.confidence_distribution!.edges[i], 0), n]) } : undefined}>{p.confidence_distribution && <Chart label="Distribution of confidence" height={Math.max(180, barHeight(classes.length))} option={histogram(p.confidence_distribution.edges, [{ name: "Records", color: SERIES[0], counts: p.confidence_distribution.counts }], { format: (v) => percent(v, 0), name: "Confidence of the predicted class" })} />}</ChartPanel>
              <ChartPanel title="Records per day" empty={!p.detection_frequency.length ? "No records in this period" : undefined} table={{ columns: ["Day", "Predicted attacks", "Records"], rows: p.detection_frequency.map((d) => [d.date, d.attacks, d.rows]) }}><Chart label="Scored records per day" height={220} option={timeSeries([{ name: "Predicted normal", color: classColor("Benign"), points: p.detection_frequency.map((d) => [Date.parse(d.date), d.rows - d.attacks]) }, { name: "Predicted attacks", color: classColor("Attack"), points: p.detection_frequency.map((d) => [Date.parse(d.date), d.attacks]) }], { step: 86_400_000 })} /></ChartPanel>
              <Panel title="Analyst verdicts" description={p.analyst_feedback.note}>{feedback.length ? <Facts items={feedback.map(([k, n]) => ({ label: humanise(k), value: count(n) }))} /> : <Empty title="No prediction has been reviewed" className="py-6" />}</Panel>
            </div>
          </>
        );
      }}</Query>
    </div>
  );
}

function Evaluations({ model }: { model: Schemas["ModelOut"] }) {
  const q = useGet("/api/v1/ml/models/{model_id}/evaluations", { params: { path: { model_id: model.id } } });
  const [chosen, setChosen] = useState("");
  return (
    <Query query={q}>{(list) => {
      const sorted = [...list].sort((a, b) => ["test", "validation", "dataset"].indexOf(a.subset) - ["test", "validation", "dataset"].indexOf(b.subset) || b.created_at.localeCompare(a.created_at));
      const e = sorted.find((x) => x.id === chosen) ?? sorted[0];
      if (!e) return <Panel><Empty title="Not evaluated" /></Panel>;
      const i = INDEPENDENCE[e.independence] ?? INDEPENDENCE.unknown;
      const name = (x: typeof e) => (x.subset === "dataset" ? "Uploaded file" : x.subset === "test" ? "Test rows" : "Validation rows");
      return (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-3">
            <Select aria-label="Evaluation" className="w-72" value={e.id} onChange={setChosen} options={sorted.map((x) => ({ value: x.id, label: `${name(x)}, ${count((x.metrics as Metrics).rows)} rows`, hint: x.subset === "validation" ? "Used to choose settings" : x.subset === "test" ? "Scored once, after all choices" : INDEPENDENCE[x.independence]?.label }))} />
            <Badge tone={i.tone}>{i.label}</Badge><span className="text-xs text-dim">{i.text} <Time at={e.created_at} /></span>
          </div>
          <EvaluationView key={e.id} metrics={e.metrics as Metrics} threshold={model.details.threshold as number | undefined} />
        </div>
      );
    }}</Query>
  );
}

function Configuration({ m }: { m: Schemas["ModelOut"] }) {
  const p = m.preprocessing as { features?: string[]; transform?: string; imputation?: string; fitted_on?: string };
  const d = m.details as { fit?: { seconds: number; cpu_seconds: number; peak_memory_mb: number }; train_rows?: number; libraries?: Record<string, string>; threshold?: number; threshold_rule?: string; calibration?: { method: string; accepted: boolean; temperature: number } | null };
  return (
    <div className="grid items-start gap-5 lg:grid-cols-2 xl:grid-cols-3">
      <Panel title="Hyperparameters"><Facts items={Object.entries(m.hyperparameters).map(([k, v]) => ({ label: humanise(k), value: Array.isArray(v) ? `${v.length > 4 ? `${v.length} values` : v.join(", ")}` : typeof v === "number" ? number(v) : String(v) }))} /></Panel>
      <Panel title="Training"><Facts items={[{ label: "Training rows", value: count(d.train_rows) }, { label: "Fitting time", value: seconds(d.fit?.seconds) }, { label: "Processor time", value: seconds(d.fit?.cpu_seconds) }, { label: "Peak memory", value: d.fit ? `${count(d.fit.peak_memory_mb)} MB` : "–" }, d.threshold !== undefined && { label: "Anomaly threshold", value: number(d.threshold) }, d.threshold_rule ? { label: "Threshold rule", value: d.threshold_rule } : null, d.calibration ? { label: "Calibration", value: d.calibration.accepted ? `${d.calibration.method}, T ${number(d.calibration.temperature)}` : "Tested, not needed" } : null, m.run_id ? { label: "Run", value: <TextLink href={`/experiments/${m.run_id}`}>Open the experiment</TextLink> } : null]} /></Panel>
      <Panel title="Artifact" description="The checksum is verified before every load"><Facts items={[{ label: "Size", value: bytes(m.artifact.size_bytes) }, { label: "SHA-256", value: <CopyText text={m.artifact.sha256}>{m.artifact.sha256.slice(0, 16)}…</CopyText> }, { label: "File", value: m.artifact.relative_path, mono: true }, { label: "Model ID", value: <CopyText text={m.id}>{m.id.slice(0, 8)}…</CopyText> }]} /></Panel>
      <Panel title="Preprocessing"><Facts items={[{ label: "Transformation", value: humanise(p.transform) }, { label: "Missing values", value: humanise(p.imputation) }, { label: "Fitted on", value: p.fitted_on ?? "–" }, { label: "Features", value: count(p.features?.length) }]} /><details className="mt-3"><summary className="text-xs text-accent">Show all features</summary><p className="mt-2 text-xs leading-5 text-dim">{p.features?.join(", ")}</p></details></Panel>
      <Panel title="Classes">{m.classes.length ? <ul className="flex flex-wrap gap-1.5">{m.classes.map((c) => <li key={c}><Badge>{c}</Badge></li>)}</ul> : <p className="text-sm text-dim">An anomaly detector has no classes.</p>}</Panel>
      <Panel title="Libraries"><Facts items={Object.entries(d.libraries ?? {}).map(([k, v]) => ({ label: k, value: v }))} /></Panel>
    </div>
  );
}

export function ModelDetail() {
  const { id } = useParams<{ id: string }>();
  const url = useUrlState();
  const [job, setJob] = useState<string>();
  const path = { params: { path: { model_id: id } } };
  const model = useGet("/api/v1/ml/models/{model_id}", path);
  useCrumb(model.data ? `${model.data.name} v${model.data.version}` : undefined);
  const refresh = ["/ml", "/performance", "/analytics"];
  const register = useAction(() => api().POST("/api/v1/ml/models/{model_id}/register", path), { refresh, success: "Model registered" });
  const activate = useAction(() => unwrap(api().POST("/api/v1/ml/models/{model_id}/activate", path)), { refresh, success: (d) => `Now used as ${(SLOTS[d.slot]?.label ?? d.slot).toLowerCase()}` });
  const test = useAction(() => unwrap(api().POST("/api/v1/ml/models/{model_id}/test-evaluation", path)), { onSuccess: (j) => setJob(j.id), success: "Test evaluation started" });
  return (
    <Query query={model} rows={8}>{(m) => {
      const tested = m.evaluations.some((e) => e.subset === "test");
      return (
        <>
          <PageHeader title={`${m.name} v${m.version}`} meta={<><StatusTag status={m.deployment_status} />{m.active_slots.map((s) => <Badge key={s} tone="good">{SLOTS[s]?.label ?? s}</Badge>)}<span>{humanise(m.algorithm)}</span><span>{humanise(m.target)} target, {m.feature_set} features</span><span>Trained <Time at={m.trained_at} /> UTC</span></>}
            actions={<>
              {!m.registered_at && <Button variant="primary" busy={register.isPending} onClick={() => register.mutate()}><PackageCheck />Register</Button>}
              {m.registered_at && !tested && <Confirm danger={false} title="Score the test rows?" action="Score once" onConfirm={() => test.mutate()} trigger={<Button busy={test.isPending}><TestTubeDiagonal />Test evaluation</Button>}><p>The test part is scored only once per registered model, so that nobody tunes a model against it. Do this after all choices are made.</p></Confirm>}
              {m.registered_at && m.deployment_status !== "active" && <Confirm danger={false} title={`Deploy ${m.name} v${m.version}?`} action="Deploy" onConfirm={() => activate.mutate()} trigger={<Button variant="primary" busy={activate.isPending}><Rocket />Deploy</Button>}><p>New analyses use this model from now on. Earlier predictions stay as they are, and you can roll back at any time.</p></Confirm>}
              <ReportButton kind="model_evaluation" recordId={m.id} />
            </>} />
          <JobStatus id={job} title="Scoring the test rows" onEnd={() => model.refetch()} />
          {m.feature_set === "capture" && m.kind !== "anomaly" && <Notice>This model uses only features that packet captures reproduce exactly. The measurements come from dataset rows; accuracy on your own network is unknown until you validate it with labelled traffic.</Notice>}
          <Tabs value={url.get("tab") ?? "evaluation"} onChange={(tab) => url.set({ tab })} items={[
            { value: "evaluation", label: "Evaluation", content: <Evaluations model={m} /> },
            { value: "explanations", label: "Explanations", content: <GlobalExplanations model={m} />, hidden: m.kind === "anomaly" },
            { value: "performance", label: "Behaviour in use", content: <PerformanceView modelId={m.id} /> },
            { value: "configuration", label: "Configuration", content: <Configuration m={m} /> },
          ]} />
        </>
      );
    }}</Query>
  );
}

/* ---------------------------------------------------------------- performance page */

export function PerformancePage() {
  const url = useUrlState();
  const deployments = useGet("/api/v1/ml/deployments");
  const slot = url.get("slot") ?? "capture-classifier";
  const deployed = deployments.data?.[slot];
  return (
    <>
      <PageHeader title="Model Performance" description="How the deployed models behave on files and traffic, next to what was measured on labelled rows." />
      <Segmented label="Deployed model" value={slot} onChange={(s) => url.set({ slot: s })} options={Object.entries(SLOTS).map(([value, s]) => ({ value, label: s.label }))} />
      <Query query={deployments}>{() => deployed ? <><p className="text-sm text-dim">Active: <TextLink href={`/models/${deployed.model.id}`}>{`${deployed.model.name} v${deployed.model.version}`}</TextLink> since <Time at={deployed.activated_at} /> UTC</p><PerformanceView key={deployed.model.id} modelId={deployed.model.id} /><MeasuredTable modelId={deployed.model.id} /></> : <Panel><Empty title="Nothing is deployed here" action={<Button asChild><Link href="/models">Open the registry</Link></Button>} /></Panel>}</Query>
    </>
  );
}

function MeasuredTable({ modelId }: { modelId: string }) {
  const q = useGet<"/api/v1/performance/models/{model_id}", Performance>("/api/v1/performance/models/{model_id}", { params: { path: { model_id: modelId }, query: { days: 30 } } });
  const anomaly = q.data?.evaluations.some((e) => e.roc_auc != null);
  return (
    <Panel title="Measured on labelled rows" flush>
      <Table label="Evaluations" rows={q.data?.evaluations} rowKey={(e) => e.id} columns={[
        { key: "subset", header: "Rows from", cell: (e) => <span className="text-ink">{humanise(e.subset)}</span> }, { key: "independence", header: "Independence", cell: (e) => <Badge tone={INDEPENDENCE[e.independence]?.tone}>{INDEPENDENCE[e.independence]?.label ?? e.independence}</Badge> }, { key: "rows", header: "Rows", align: "right", cell: (e) => count(e.rows) },
        ...(anomaly ? [{ key: "auc", header: "ROC AUC", align: "right" as const, cell: (e: Performance["evaluations"][0]) => score(e.roc_auc) }] : [{ key: "accuracy", header: "Accuracy", align: "right" as const, cell: (e: Performance["evaluations"][0]) => score(e.accuracy) }, { key: "f1", header: "Macro F1", align: "right" as const, cell: (e: Performance["evaluations"][0]) => score(e.macro_f1) }]),
        { key: "detected", header: "Attacks detected", align: "right", cell: (e) => percent(e.attack_detection_rate) }, { key: "fpr", header: "False positive rate", align: "right", cell: (e) => percent(e.benign_false_positive_rate, 2) }, { key: "at", header: "Measured (UTC)", cell: (e) => <Time at={e.created_at} className="text-xs" />, from: "lg" },
      ]} />
    </Panel>
  );
}

/* ---------------------------------------------------------------- comparison */

interface Compared { model_version_id: string; name: string; version: number; algorithm: string; kind: string; deployment_status: string; accuracy: number; macro_precision: number; macro_recall: number; macro_f1: number; weighted_f1: number; macro_pr_auc: number | null; benign_false_positive_rate: number; attack_detection_rate: number; per_class: ClassMetrics[]; novel_rows_macro_f1: number | null; ece: number | null; training_seconds: number | null; peak_memory_mb: number | null; latency: { single_row_median_ms: number; batch_rows_per_second: number } | null; artifact_bytes: number }

const MEASURES: { key: string; label: string; get: (m: Compared) => number | null | undefined; format: (v: number | null | undefined) => string; better: "higher" | "lower" }[] = [
  { key: "macro_f1", label: "Macro F1", get: (m) => m.macro_f1, format: score, better: "higher" },
  { key: "accuracy", label: "Accuracy", get: (m) => m.accuracy, format: score, better: "higher" },
  { key: "weighted_f1", label: "Weighted F1", get: (m) => m.weighted_f1, format: score, better: "higher" },
  { key: "macro_precision", label: "Precision", get: (m) => m.macro_precision, format: score, better: "higher" },
  { key: "macro_recall", label: "Recall", get: (m) => m.macro_recall, format: score, better: "higher" },
  { key: "macro_pr_auc", label: "PR AUC", get: (m) => m.macro_pr_auc, format: score, better: "higher" },
  { key: "fpr", label: "False positive rate", get: (m) => m.benign_false_positive_rate, format: (v) => percent(v, 2), better: "lower" },
  { key: "ece", label: "Calibration error", get: (m) => m.ece, format: score, better: "lower" },
  { key: "training", label: "Training time", get: (m) => m.training_seconds, format: seconds, better: "lower" },
  { key: "latency", label: "Time per record", get: (m) => m.latency?.single_row_median_ms, format: (v) => (v == null ? "–" : `${number(v, 3)} ms`), better: "lower" },
  { key: "size", label: "Model size", get: (m) => m.artifact_bytes, format: bytes, better: "lower" },
];

export function ComparisonPage() {
  const url = useUrlState();
  const { options } = useSplits();
  const split = url.get("split") ?? options[0]?.value;
  const target = (url.get("target") ?? "class") as "class" | "binary" | "label";
  const features = (url.get("features") ?? "full") as "full" | "capture";
  const subset = (url.get("subset") ?? "test") as "test" | "validation";
  const measure = MEASURES.find((m) => m.key === url.get("by")) ?? MEASURES[0];
  const up = url.get("dir") ? url.get("dir") === "asc" : measure.better === "lower";
  const q = useGet<"/api/v1/ml/comparison", { models: Compared[]; metric_definitions: Record<string, string> }>("/api/v1/ml/comparison", { params: { query: { split_id: split ?? "", target, feature_set: features, subset } } }, { enabled: Boolean(split) });
  const models = useMemo(() => [...(q.data?.models ?? [])].sort((a, b) => ((measure.get(a) ?? Infinity) - (measure.get(b) ?? Infinity)) * (up ? 1 : -1)), [q.data, measure, up]);
  const classes = models[0]?.per_class.map((c) => c.class) ?? [];
  const label = (m: Compared) => `${m.name} v${m.version}`;
  return (
    <>
      <PageHeader title="Model Comparison" description="Only models with the same split, target and features appear together. Anything else would not be a fair comparison." actions={<ReportButton kind="model_comparison" parameters={{ model_version_ids: models.slice(0, 20).map((m) => m.model_version_id) }} disabled={models.length < 2} />} />
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Training data" className="w-72">{(p) => <Select {...p} value={split} onChange={(v) => url.set({ split: v })} options={options} />}</Field>
        <Field label="Target" className="w-44">{(p) => <Select {...p} value={target} onChange={(v) => url.set({ target: v })} options={[{ value: "class", label: "Attack class" }, { value: "binary", label: "Benign or attack" }, { value: "label", label: "Original label" }]} />}</Field>
        <Field label="Features" className="w-44">{(p) => <Select {...p} value={features} onChange={(v) => url.set({ features: v })} options={[{ value: "full", label: "Full features" }, { value: "capture", label: "Capture features" }]} />}</Field>
        <Field label="Measured on" className="w-44">{(p) => <Select {...p} value={subset} onChange={(v) => url.set({ subset: v })} options={[{ value: "test", label: "Test rows" }, { value: "validation", label: "Validation rows" }]} />}</Field>
      </div>
      <Query query={q}>{(d) => models.length === 0 ? <Panel><Empty title="No evaluated model in this group">Choose another target or feature set, or train a model for it.</Empty></Panel> : (
        <>
          <Panel title={`${models.length} comparable models`} description="Choose a column to sort and to draw it below. The best value of each column is marked" flush>
            <div className="overflow-x-auto">
              <table className="w-full text-sm" aria-label="Model comparison">
                <thead><tr className="border-b bg-base/60 text-xs text-dim"><th scope="col" className="sticky left-0 bg-base px-3 py-2 text-left font-medium">Model</th>{MEASURES.map((m) => <th key={m.key} scope="col" aria-sort={m.key === measure.key ? (up ? "ascending" : "descending") : undefined} className="px-3 py-2 text-right font-medium"><Tip text={`${d.metric_definitions[m.key === "fpr" ? "benign_false_positive_rate" : m.key] ?? ""} ${m.better === "higher" ? "Higher" : "Lower"} is better.`}><button type="button" className={m.key === measure.key ? "text-accent" : "hover:text-ink"} onClick={() => url.set({ by: m.key, dir: m.key === measure.key ? (up ? "desc" : "asc") : null })}>{m.label}{m.key === measure.key ? (up ? " ↑" : " ↓") : ""}</button></Tip></th>)}</tr></thead>
                <tbody>{models.map((m) => (
                  <tr key={m.model_version_id} className="border-b border-line/60 last:border-b-0 hover:bg-raised/60"><td className="sticky left-0 whitespace-nowrap bg-card px-3 py-2"><TextLink href={`/models/${m.model_version_id}`}>{label(m)}</TextLink>{m.deployment_status === "active" && <Badge tone="good" className="ml-2">Active</Badge>}</td>
                    {MEASURES.map((x) => { const v = x.get(m); const all = models.map(x.get).filter((n): n is number => n != null); const best = v != null && v === (x.better === "higher" ? Math.max(...all) : Math.min(...all)); return <td key={x.key} className={`whitespace-nowrap px-3 py-2 text-right num ${best ? "font-semibold text-[#7fd6b6]" : x.key === measure.key ? "text-ink" : "text-soft"}`}>{x.format(v)}</td>; })}</tr>))}
                </tbody>
              </table>
            </div>
          </Panel>
          <div className="grid items-start gap-5 xl:grid-cols-2">
            <ChartPanel title={measure.label} description={`${measure.better === "higher" ? "Higher" : "Lower"} is better. Bars start at zero`} table={{ columns: ["Model", measure.label], rows: models.map((m) => [label(m), measure.format(measure.get(m))]) }}><Chart label={`${measure.label} per model`} height={barHeight(models.length)} option={bars(models.map((m) => ({ name: label(m), value: measure.get(m) ?? 0, color: m.deployment_status === "active" ? "#38bdd8" : "#3c6473", note: m.deployment_status === "active" ? "Deployed" : undefined })), { format: (v) => measure.format(v), labelWidth: 210 })} /></ChartPanel>
            {classes.length <= 10 && <ChartPanel title="F1 per class" description="Shows which attacks a model finds hard" table={{ columns: ["Model", ...classes], rows: models.map((m) => [label(m), ...m.per_class.map((c) => score(c.f1))]) }}><Chart label="F1 per class and model" height={110 + models.length * 28} option={heat(models.map(label), classes, models.map((m) => m.per_class.map((c) => c.f1 ?? 0)), { format: (v) => v.toFixed(2) })} /></ChartPanel>}
          </div>
        </>
      )}</Query>
    </>
  );
}
