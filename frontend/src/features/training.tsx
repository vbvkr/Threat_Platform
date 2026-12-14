"use client";

import { BrainCircuit, CircleCheck, GitCompareArrows, ListChecks, Play, RotateCcw } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { Chart, ChartPanel } from "@/components/charts/chart";
import { barHeight, bars } from "@/components/charts/options";
import { PagedTable, type Column } from "@/components/data-table";
import { StatusTag, TextLink, Time } from "@/components/domain";
import { FilterBar, FilterSelect } from "@/components/filters";
import { useCrumb } from "@/components/shell/shell";
import { Button } from "@/components/ui/button";
import { Badge, Empty, Facts, Metric, MetricRow, Notice, PageHeader, Panel, Query, Tabs } from "@/components/ui/display";
import { CheckField, Field, Input, Select } from "@/components/ui/form";
import { JobStatus } from "@/components/workflow";
import { api, ApiError, problems, unwrap, useAction, useGet, type Schemas } from "@/lib/api";
import { classColor, optionsOf } from "@/lib/domain";
import { count, entries, humanise, number, score, seconds } from "@/lib/format";
import { isActive, usePaging, useUrlState } from "@/lib/hooks";
import type { Counts } from "@/lib/shapes";
import { cn } from "@/lib/utils";

import { EvaluationView, type Metrics } from "./evaluation";

interface Parameter { type: "integer" | "number" | "string" | "array"; title: string; description?: string; default?: unknown; minimum?: number; exclusiveMinimum?: number; maximum?: number; enum?: string[]; maxItems?: number; items?: { minimum?: number; maximum?: number } }
interface Algorithm { key: string; title: string; primary: boolean; default_transform: string; defaults: Record<string, unknown>; parameters: Record<string, Parameter>; explanations: string[] }
export interface Algorithms { classifiers: Algorithm[]; anomaly_detectors: { key: string; title: string; default_reference_rows: number; max_reference_rows: number }[] }
export const useAlgorithms = () => useGet<"/api/v1/ml/algorithms", Algorithms>("/api/v1/ml/algorithms", undefined, { staleTime: Infinity });

const TARGETS = [{ value: "class", label: "Attack class", hint: "Benign and seven attack classes" }, { value: "binary", label: "Benign or attack", hint: "Two classes" }, { value: "label", label: "Original label", hint: "All 33 attack variants, slower" }];
const FEATURE_SETS = [{ value: "full", label: "Full features", hint: "52 features, for CSV and Parquet files" }, { value: "capture", label: "Capture features", hint: "36 features that packet captures reproduce exactly" }];
const WEIGHTS = [{ value: "sqrt_balanced", label: "Moderate balance", hint: "Square root of the inverse frequency" }, { value: "balanced", label: "Full balance", hint: "Inverse frequency" }, { value: "none", label: "No weighting" }];
const TRANSFORMS = [{ value: "auto", label: "Recommended for the algorithm" }, { value: "standard", label: "Standard scaling" }, { value: "log_standard", label: "Logarithm, then standard scaling" }];

/** The split of the approved dataset. Uploaded files have none, so they cannot be chosen here. */
export function useSplits() {
  const primary = useGet("/api/v1/datasets", { params: { query: { kind: "primary", page_size: 10 } } });
  const dataset = primary.data?.items[0];
  const splits = useGet("/api/v1/datasets/{dataset_id}/splits", { params: { path: { dataset_id: dataset?.id ?? "" } } }, { enabled: Boolean(dataset) });
  return { dataset, splits: splits.data, options: (splits.data ?? []).map((s) => ({ value: s.id, label: `${dataset?.name}, ${count(s.train_rows)} training rows`, hint: `${humanise(s.strategy)}, seed ${s.seed}` })) };
}

function limits(p: Parameter) {
  const from = p.exclusiveMinimum !== undefined ? `above ${p.exclusiveMinimum}` : p.minimum !== undefined ? `from ${p.minimum}` : "";
  return [from, p.maximum !== undefined ? `to ${count(p.maximum)}` : ""].filter(Boolean).join(" ");
}

function parse(p: Parameter, text: string): unknown {
  if (p.type === "string") return text;
  if (p.type === "array") return text.split(",").map((x) => Number(x.trim())).filter((x) => x);
  return Number(text);
}

function ProblemList({ error }: { error: ApiError }) {
  const list = problems(error);
  return <Notice kind="error" title={error.message}>{list.length > 0 && <ul className="list-disc pl-4">{list.map((p) => <li key={p}>{p}</li>)}</ul>}</Notice>;
}

function ClassifierForm() {
  const router = useRouter();
  const algorithms = useAlgorithms();
  const { options: splitOptions } = useSplits();
  const [key, setKey] = useState("lightgbm");
  const [form, setForm] = useState({ split: "", target: "class", feature_set: "full", class_weight: "sqrt_balanced", transform: "auto", train_rows: "", seed: "42", name: "", strategy: "holdout", folds: "3", calibrate: true });
  const [values, setValues] = useState<Record<string, string>>({});
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  const algorithm = algorithms.data?.classifiers.find((a) => a.key === key);
  const split = form.split || splitOptions[0]?.value || "";
  const body = () => ({
    algorithm: key, split_id: split, target: form.target, feature_set: form.feature_set, class_weight: form.class_weight, transform: form.transform, seed: Number(form.seed), calibrate: form.calibrate, save_model: true,
    name: form.name.trim() || null, train_rows: form.train_rows ? Number(form.train_rows) : null, validation: { strategy: form.strategy, folds: Number(form.folds) },
    hyperparameters: Object.fromEntries(Object.entries(values).filter(([k, v]) => v !== "" && algorithm?.parameters[k]).map(([k, v]) => [k, parse(algorithm!.parameters[k], v)])),
  }) as Schemas["TrainingConfig"];
  const check = useAction(() => unwrap(api().POST("/api/v1/ml/training-runs/validate", { body: body() })), { quiet: true });
  const start = useAction(() => unwrap(api().POST("/api/v1/ml/training-runs", { body: body() })), { quiet: true, refresh: ["/ml/training-runs", "/jobs"], onSuccess: (r) => router.push(`/experiments/${r.id}`) });
  const error = start.error ?? check.error;
  const edited = () => { check.reset(); start.reset(); };

  return (
    <Query query={algorithms}>{(a) => (
      <form className="grid grid-cols-1 items-start gap-5 xl:grid-cols-[minmax(0,1fr)_22rem]" onSubmit={(e) => { e.preventDefault(); start.mutate(); }} onChange={edited}>
        <div className="space-y-5">
          <Panel title="Algorithm">
            <div role="radiogroup" aria-label="Algorithm" className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
              {a.classifiers.map((c) => (
                <button key={c.key} type="button" role="radio" aria-checked={key === c.key} onClick={() => { setKey(c.key); setValues({}); edited(); }}
                  className={cn("rounded-md border bg-base px-3 py-2.5 text-left transition-colors hover:border-line-strong hover:bg-raised", key === c.key && "border-accent/60 bg-accent/[0.07] hover:border-accent/60")}>
                  <span className="block text-sm font-medium text-ink">{c.title}</span><span className="block text-xs text-dim">{c.primary ? "Primary model" : "Additional model"}</span>
                </button>
              ))}
            </div>
          </Panel>
          <Panel title="Hyperparameters" description="Empty fields use the default. The server accepts only these settings and ranges" actions={Object.values(values).some(Boolean) && <Button size="sm" variant="ghost" onClick={() => setValues({})}><RotateCcw />Defaults</Button>}>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {algorithm && Object.entries(algorithm.parameters).map(([name, p]) => (
                <Field key={name} label={humanise(name)} hint={p.type === "array" ? "Sizes separated by commas" : [p.description, limits(p)].filter(Boolean).join(", ")}>{(f) => p.enum ? (
                  <Select {...f} value={values[name] ?? ""} onChange={(v) => { setValues({ ...values, [name]: v }); edited(); }} clearable={`Default (${String(algorithm.defaults[name])})`} options={optionsOf(p.enum, (v) => v)} />
                ) : (
                  <Input {...f} className="font-mono" inputMode={p.type === "array" ? "text" : "decimal"} value={values[name] ?? ""} placeholder={String(algorithm.defaults[name] ?? p.default)} onChange={(e) => setValues({ ...values, [name]: e.target.value })} />
                )}</Field>
              ))}
            </div>
          </Panel>
          <Panel title="Preprocessing and validation">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <Field label="Class weighting" hint="Rare attacks count more">{(f) => <Select {...f} value={form.class_weight} onChange={(v) => set({ class_weight: v })} options={WEIGHTS} />}</Field>
              <Field label="Transformation" hint="Fitted on training rows only">{(f) => <Select {...f} value={form.transform} onChange={(v) => set({ transform: v })} options={TRANSFORMS} />}</Field>
              <Field label="Validation strategy">{(f) => <Select {...f} value={form.strategy} onChange={(v) => set({ strategy: v })} options={[{ value: "holdout", label: "Validation part of the split" }, { value: "blocked_cv", label: "Also cross-validate", hint: "Blocks keep neighbouring rows together. Slower" }]} />}</Field>
              {form.strategy === "blocked_cv" && <Field label="Folds" hint="from 2 to 10">{(f) => <Input {...f} inputMode="numeric" value={form.folds} onChange={(e) => set({ folds: e.target.value })} />}</Field>}
              <Field label="Random seed">{(f) => <Input {...f} inputMode="numeric" value={form.seed} onChange={(e) => set({ seed: e.target.value })} />}</Field>
              <CheckField className="self-center" label="Calibrate the confidence" hint="Kept only when it helps on unused rows" checked={form.calibrate} onCheckedChange={(v) => set({ calibrate: v === true })} />
            </div>
          </Panel>
        </div>
        <Panel title="Run" className="xl:sticky xl:top-18">
          <div className="space-y-4">
            <Field label="Training data" hint="CIC-IDS-Collection is the only training dataset">{(f) => <Select {...f} value={split} onChange={(v) => set({ split: v })} options={splitOptions} placeholder="No split exists yet" />}</Field>
            <Field label="Rows used" hint="Empty uses all training rows. A smaller part gives a quick trial">{(f) => <Input {...f} inputMode="numeric" value={form.train_rows} placeholder="All" onChange={(e) => set({ train_rows: e.target.value.replace(/\D/g, "") })} />}</Field>
            <Field label="Target">{(f) => <Select {...f} value={form.target} onChange={(v) => set({ target: v })} options={TARGETS} />}</Field>
            <Field label="Features">{(f) => <Select {...f} value={form.feature_set} onChange={(v) => set({ feature_set: v })} options={FEATURE_SETS} />}</Field>
            <Field label="Run name">{(f) => <Input {...f} value={form.name} maxLength={120} placeholder={`${key.replaceAll("_", "-")}-${form.target}-${form.feature_set}`} onChange={(e) => set({ name: e.target.value })} />}</Field>
            {error && <ProblemList error={error} />}
            {check.isSuccess && <p className="flex items-center gap-2 text-sm text-[#7fd6b6]"><CircleCheck className="size-4" />The configuration is valid.</p>}
            <div className="flex gap-2"><Button type="submit" variant="primary" className="flex-1" busy={start.isPending} disabled={!split}><Play />Start training</Button><Button busy={check.isPending} disabled={!split} onClick={() => check.mutate()}>Check</Button></div>
            <p className="text-xs text-dim">Training runs in the background. The new model is stored as a candidate: it is neither registered nor deployed by itself.</p>
          </div>
        </Panel>
      </form>
    )}</Query>
  );
}

function AnomalyForm() {
  const router = useRouter();
  const algorithms = useAlgorithms();
  const { options: splitOptions } = useSplits();
  const [f, setF] = useState({ algorithm: "isolation_forest", feature_set: "capture", reference_rows: "", rate: "0.01", n_estimators: "200", n_neighbors: "20", nu: "0.01", name: "", seed: "42" });
  const set = (c: Partial<typeof f>) => setF({ ...f, ...c });
  const info = algorithms.data?.anomaly_detectors.find((a) => a.key === f.algorithm);
  const start = useAction(() => unwrap(api().POST("/api/v1/anomalies/detectors", { body: {
    algorithm: f.algorithm as "isolation_forest", split_id: splitOptions[0].value, feature_set: f.feature_set as "full", reference_rows: f.reference_rows ? Number(f.reference_rows) : null, target_false_positive_rate: Number(f.rate),
    n_estimators: Number(f.n_estimators), n_neighbors: Number(f.n_neighbors), nu: Number(f.nu), seed: Number(f.seed), max_samples: 1024, name: f.name || null } })), { quiet: true, refresh: ["/ml/training-runs", "/jobs"], onSuccess: (r) => router.push(`/experiments/${r.id}`) });
  return (
    <Panel title="Anomaly detector" description="Learns what benign training traffic looks like. It never sees attack labels" className="max-w-4xl">
      <form onSubmit={(e) => { e.preventDefault(); start.mutate(); }} className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Field label="Algorithm">{(p) => <Select {...p} value={f.algorithm} onChange={(v) => set({ algorithm: v })} options={(algorithms.data?.anomaly_detectors ?? []).map((a) => ({ value: a.key, label: a.title }))} />}</Field>
          <Field label="Features">{(p) => <Select {...p} value={f.feature_set} onChange={(v) => set({ feature_set: v })} options={FEATURE_SETS} />}</Field>
          <Field label="Benign reference rows" hint={info && `At most ${count(info.max_reference_rows)}`}>{(p) => <Input {...p} inputMode="numeric" value={f.reference_rows} placeholder={info && String(info.default_reference_rows)} onChange={(e) => set({ reference_rows: e.target.value })} />}</Field>
          <Field label="Accepted false positive rate" hint="Sets the threshold on benign validation rows">{(p) => <Input {...p} inputMode="decimal" value={f.rate} onChange={(e) => set({ rate: e.target.value })} />}</Field>
          {f.algorithm === "isolation_forest" && <Field label="Trees">{(p) => <Input {...p} inputMode="numeric" value={f.n_estimators} onChange={(e) => set({ n_estimators: e.target.value })} />}</Field>}
          {f.algorithm === "local_outlier_factor" && <Field label="Neighbours">{(p) => <Input {...p} inputMode="numeric" value={f.n_neighbors} onChange={(e) => set({ n_neighbors: e.target.value })} />}</Field>}
          {f.algorithm === "one_class_svm" && <Field label="Nu" hint="Upper limit for the share of outliers in training">{(p) => <Input {...p} inputMode="decimal" value={f.nu} onChange={(e) => set({ nu: e.target.value })} />}</Field>}
          <Field label="Run name">{(p) => <Input {...p} value={f.name} placeholder="Optional" onChange={(e) => set({ name: e.target.value })} />}</Field>
        </div>
        {start.error && <ProblemList error={start.error} />}
        <Button type="submit" variant="primary" busy={start.isPending} disabled={!splitOptions.length}><Play />Start training</Button>
      </form>
    </Panel>
  );
}

function EnsembleForm() {
  const router = useRouter();
  const [group, setGroup] = useState("");
  const [members, setMembers] = useState<string[]>([]);
  const [method, setMethod] = useState("soft_voting");
  const [name, setName] = useState("");
  const models = useGet("/api/v1/ml/models", { params: { query: { kind: "classifier", page_size: 200 } } });
  // Members must predict the same classes from the same features of the same split. The server checks this again.
  const groups = useMemo(() => {
    const all = new Map<string, Schemas["ModelSummary"][]>();
    for (const m of models.data?.items ?? []) { const k = `${m.target}|${m.feature_set}|${m.split_id}`; all.set(k, [...(all.get(k) ?? []), m]); }
    return [...all].filter(([, list]) => list.length > 1);
  }, [models.data]);
  const current = groups.find(([k]) => k === group) ?? groups[0];
  const start = useAction(() => unwrap(api().POST("/api/v1/ml/ensembles", { body: { name: name.trim(), method: method as "stacking", member_ids: members, folds: 3, seed: 42 } })), { quiet: true, refresh: ["/ml/training-runs", "/jobs"], onSuccess: (r) => router.push(`/experiments/${r.id}`) });
  return (
    <Panel title="Ensemble" description="Combines trained classifiers. It is only better when the measurement says so" className="max-w-4xl">
      {groups.length === 0 ? <Empty title="Two comparable classifiers are needed first">Train at least two classifiers with the same target and features.</Empty> : (
        <form onSubmit={(e) => { e.preventDefault(); start.mutate(); }} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="Comparable models">{(p) => <Select {...p} value={current?.[0]} onChange={(v) => { setGroup(v); setMembers([]); }} options={groups.map(([k, list]) => ({ value: k, label: `${humanise(list[0].target)} target, ${list[0].feature_set} features`, hint: `${list.length} models` }))} />}</Field>
            <Field label="Method">{(p) => <Select {...p} value={method} onChange={setMethod} options={[{ value: "soft_voting", label: "Soft voting", hint: "Mean of the probabilities" }, { value: "weighted_voting", label: "Weighted voting", hint: "Weights from validation rows" }, { value: "stacking", label: "Stacking", hint: "A second model learns to combine them" }]} />}</Field>
            <Field label="Name" required>{(p) => <Input {...p} value={name} onChange={(e) => setName(e.target.value)} />}</Field>
          </div>
          <fieldset><legend className="mb-2 text-xs font-medium text-soft">Members (two or more)</legend><div className="grid gap-2 sm:grid-cols-2">{current?.[1].map((m) => <CheckField key={m.id} label={`${m.name} v${m.version}`} hint={humanise(m.algorithm)} checked={members.includes(m.id)} onCheckedChange={(on) => setMembers(on ? [...members, m.id] : members.filter((x) => x !== m.id))} />)}</div></fieldset>
          {start.error && <ProblemList error={start.error} />}
          <Button type="submit" variant="primary" busy={start.isPending} disabled={members.length < 2 || !name.trim()}><Play />Build ensemble</Button>
        </form>
      )}
    </Panel>
  );
}

export function TrainingPage() {
  const url = useUrlState();
  const active = useGet("/api/v1/jobs", { params: { query: { status: "running", page_size: 1 } } }, { refetchInterval: 3000 });
  return (
    <>
      <PageHeader title="Model Training" description="Every run is stored with its complete configuration, log and measurements." actions={<Button asChild><Link href="/experiments"><ListChecks />All experiments</Link></Button>} />
      {active.data?.items[0] && <Notice>Another job is running now ({humanise(active.data.items[0].type).toLowerCase()}). A new run waits in the queue until it ends.</Notice>}
      <Tabs value={url.get("kind") ?? "classifier"} onChange={(kind) => url.set({ kind })} items={[{ value: "classifier", label: "Classifier", content: <ClassifierForm /> }, { value: "anomaly", label: "Anomaly detector", content: <AnomalyForm /> }, { value: "ensemble", label: "Ensemble", content: <EnsembleForm /> }]} />
    </>
  );
}

/* ---------------------------------------------------------------- experiments */

type RunSummary = Schemas["TrainingRunSummary"];
const RUN_COLUMNS: Column<RunSummary>[] = [
  { key: "name", header: "Experiment", sort: "name", cell: (r) => <span className="font-medium text-ink">{r.name}</span> },
  { key: "algorithm", header: "Algorithm", cell: (r) => humanise(r.algorithm), from: "md" },
  { key: "target", header: "Target", cell: (r) => humanise(r.target) },
  { key: "features", header: "Features", cell: (r) => humanise(r.feature_set), from: "lg" },
  { key: "status", header: "Status", cell: (r) => <StatusTag status={r.status} /> },
  { key: "model", header: "Model", cell: (r) => (r.model_version_id ? <TextLink href={`/models/${r.model_version_id}`}>Open model</TextLink> : <span className="text-dim">Not kept</span>), from: "md" },
  { key: "at", header: "Started (UTC)", sort: "created_at", cell: (r) => <Time at={r.created_at} className="text-xs" />, from: "lg" },
];

export function ExperimentList() {
  const url = useUrlState();
  const paging = usePaging(url, { sort: "created_at" });
  const algorithms = useAlgorithms();
  const runs = useGet("/api/v1/ml/training-runs", { params: { query: { ...paging, algorithm: url.get("algorithm"), target: url.get("target") as "class" | undefined } } }, { refetchInterval: (q) => (q.state.data?.items.some((r) => isActive(r.status)) ? 2500 : false) });
  const names = [...(algorithms.data?.classifiers ?? []), ...(algorithms.data?.anomaly_detectors ?? [])].map((a) => ({ value: a.key, label: a.title }));
  return (
    <>
      <PageHeader title="Experiments" description="Every training run, including trials whose model was not kept. Open a run to see its configuration, log and results again." actions={<><Button asChild><Link href="/comparison"><GitCompareArrows />Compare models</Link></Button><Button asChild variant="primary"><Link href="/training"><BrainCircuit />New run</Link></Button></>} />
      <Panel title="Runs" flush actions={<FilterBar url={url} keys={["algorithm", "target"]}>
        <FilterSelect url={url} name="algorithm" all="All algorithms" options={[...names, { value: "soft_voting", label: "Soft voting" }, { value: "weighted_voting", label: "Weighted voting" }, { value: "stacking", label: "Stacking" }]} />
        <FilterSelect url={url} name="target" all="All targets" options={[...TARGETS.map(({ value, label }) => ({ value, label })), { value: "anomaly", label: "Anomaly" }]} /></FilterBar>}>
        <PagedTable label="Training runs" columns={RUN_COLUMNS} query={runs} url={url} paging={paging} rowKey={(r) => r.id} href={(r) => `/experiments/${r.id}`} noun="runs" empty={<Empty title="No run matches" action={<Button asChild><Link href="/training">Configure a run</Link></Button>} />} />
      </Panel>
    </>
  );
}

interface Cost { seconds: number; cpu_seconds: number; peak_memory_mb: number }
interface RunResult { fit?: Cost; total?: Cost; train_rows?: number; validation?: Metrics; calibration?: { method: string; accepted: boolean; ece_before: number; ece_after: number; temperature: number } | null; cross_validation?: Record<string, unknown> | null; train_class_counts?: Counts | null; threshold?: number; ensemble?: { improvement: { macro_f1_difference: number; confidence_interval_95: [number, number]; compared_with?: string } | null; member_validation_macro_f1: Record<string, number> } }

function Log({ id, running }: { id: string; running: boolean }) {
  const log = useGet("/api/v1/ml/training-runs/{run_id}/logs", { params: { path: { run_id: id } } }, { refetchInterval: running ? 2500 : false, retry: false });
  return (
    <Panel title="Log" description={log.data?.truncated ? "The end of a longer log" : undefined}>
      {log.error ? <Empty title="No log is stored for this run">{log.error.status === 404 ? "The run has not written anything, or retention removed its log file." : log.error.message}</Empty> : <pre tabIndex={0} className="max-h-[30rem] overflow-auto whitespace-pre-wrap rounded-md border bg-bg p-3 font-mono text-xs leading-5 text-soft">{log.data?.text || "Waiting for the first line…"}</pre>}
    </Panel>
  );
}

export function ExperimentDetail() {
  const { id } = useParams<{ id: string }>();
  const url = useUrlState();
  const run = useGet("/api/v1/ml/training-runs/{run_id}", { params: { path: { run_id: id } } }, { refetchInterval: (q) => (q.state.data && isActive(q.state.data.status) ? 2000 : false) });
  useCrumb(run.data?.name);
  return (
    <Query query={run} rows={8}>{(r) => {
      const result = (r.result ?? {}) as RunResult;
      const v = result.validation;
      const running = isActive(r.status);
      const classes = entries(result.train_class_counts);
      const members = entries(result.ensemble?.member_validation_macro_f1);
      const gain = result.ensemble?.improvement;
      return (
        <>
          <PageHeader title={r.name} meta={<><StatusTag status={r.status} /><span>{humanise(r.algorithm)}</span><span>{humanise(r.target)} target, {r.feature_set} features</span><span><Time at={r.created_at} /> UTC</span></>}
            actions={r.model_version_id && <Button asChild variant="primary"><Link href={`/models/${r.model_version_id}`}>Open the model</Link></Button>} />
          {running && <JobStatus id={r.job_id} title="Training" onEnd={() => run.refetch()} />}
          {r.status === "failed" && <Notice kind="error" title="The run failed">{r.job?.error_message}</Notice>}
          {r.status === "cancelled" && <Notice kind="warn" title="The run was cancelled">No model was stored.</Notice>}
          {r.result && (
            <MetricRow>
              <Metric label={v?.roc_auc !== undefined ? "ROC AUC" : "Macro F1"} value={score(v?.roc_auc ?? v?.macro_f1)} note="Validation rows" /><Metric label="Training rows" value={count(result.train_rows ?? undefined)} /><Metric label="Fitting time" value={seconds(result.fit?.seconds)} note={`${seconds(result.fit?.cpu_seconds)} of processor time`} />
              <Metric label="Whole run" value={seconds(result.total?.seconds)} /><Metric label="Peak memory" value={result.total ? `${count(result.total.peak_memory_mb)} MB` : "–"} /><Metric label="Calibration" value={result.calibration ? (result.calibration.accepted ? "Applied" : "Not needed") : "–"} note={result.calibration ? `Error ${score(result.calibration.ece_before)} to ${score(result.calibration.ece_after)}` : undefined} />
            </MetricRow>
          )}
          <Tabs value={url.get("tab") ?? (v ? "results" : "log")} onChange={(tab) => url.set({ tab })} items={[
            { value: "results", label: "Validation results", hidden: !v, content: v && <EvaluationView metrics={v} threshold={result.threshold} /> },
            { value: "log", label: "Log", content: <Log id={r.id} running={running} /> },
            { value: "config", label: "Configuration", content: (
              <div className="grid items-start gap-5 xl:grid-cols-2">
                <Panel title="Stored configuration"><Facts items={Object.entries(r.config as Record<string, unknown>).filter(([k]) => k !== "hyperparameters" && k !== "member_ids").map(([k, x]) => ({ label: humanise(k), value: x === null ? "Default" : typeof x === "object" ? JSON.stringify(x) : String(x), mono: k.endsWith("_id") }))} /></Panel>
                <div className="space-y-5">
                  {Boolean(r.config.hyperparameters) && <Panel title="Hyperparameters"><Facts items={Object.entries(r.config.hyperparameters as Record<string, unknown>).map(([k, x]) => ({ label: humanise(k), value: Array.isArray(x) ? x.join(", ") : typeof x === "number" ? number(x) : String(x) }))} /></Panel>}
                  {members.length > 0 && <Panel title="Members" description={gain ? `${gain.macro_f1_difference >= 0 ? "+" : ""}${number(gain.macro_f1_difference, 4)} macro F1 against the best member (95% interval ${number(gain.confidence_interval_95[0], 4)} to ${number(gain.confidence_interval_95[1], 4)})` : undefined}><Facts items={members.map(([k, x]) => ({ label: k, value: score(x) }))} /></Panel>}
                  {classes.length > 0 && <ChartPanel title="Training rows per class" table={{ columns: ["Class", "Rows"], rows: classes }}><Chart label="Training rows per class" height={barHeight(classes.length)} option={bars(classes.map(([name, value]) => ({ name, value, color: classColor(name) })), { labelWidth: 100 })} /></ChartPanel>}
                  {result.cross_validation && <Panel title="Cross-validation"><pre tabIndex={0} className="overflow-auto font-mono text-xs text-soft">{JSON.stringify(result.cross_validation, null, 2)}</pre></Panel>}
                </div>
              </div>
            ) },
          ]} />
          {!r.model_version_id && r.status === "completed" && <p className="text-xs text-dim">This was a trial run. Its results were kept, its model file was not. <Badge>Trial</Badge></p>}
        </>
      );
    }}</Query>
  );
}
