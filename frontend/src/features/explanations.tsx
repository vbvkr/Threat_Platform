"use client";

import { Sparkles } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { Chart, ChartPanel } from "@/components/charts/chart";
import { barHeight, bars, heat } from "@/components/charts/options";
import { PagedTable, Table } from "@/components/data-table";
import { ClassTag, TextLink, Time } from "@/components/domain";
import { FilterBar, FilterSelect } from "@/components/filters";
import { useCrumb } from "@/components/shell/shell";
import { Button } from "@/components/ui/button";
import { Badge, Empty, Facts, Metric, MetricRow, Notice, PageHeader, Panel, Query, Segmented } from "@/components/ui/display";
import { Field, Select } from "@/components/ui/form";
import { CaseButton, JobStatus, QuantileStrip } from "@/components/workflow";
import { api, unwrap, useAction, useGet, type Schemas } from "@/lib/api";
import { classColor, SERIES } from "@/lib/domain";
import { count, humanise, number, percent, score, seconds } from "@/lib/format";
import { usePaging, useUrlState } from "@/lib/hooks";

import { useNames } from "./file-analysis";
import { FeatureValues } from "./prediction";

type Method = "shap_global" | "permutation" | "interactions" | "disagreement";
const METHODS: Record<Method, { label: string; text: string }> = {
  shap_global: { label: "SHAP importance", text: "Mean size of each feature's contribution. A long bar changes predictions a lot, in whichever direction." },
  permutation: { label: "Permutation importance", text: "How much macro F1 falls when the values of one feature are shuffled. Near zero: the model can do without it." },
  interactions: { label: "Feature interactions", text: "Pairs of features whose joint effect differs from the sum of their single effects." },
  disagreement: { label: "Model disagreement", text: "Where models with the same task give different answers for the same rows." },
};

interface GlobalResult {
  rows: number; caution?: string; explainer?: string; output_space?: string; overall?: { feature: string; mean_abs_shap: number }[]; per_class?: Record<string, { feature: string; mean_abs_shap: number }[]>;
  features?: { feature: string; macro_f1_drop: number; std: number }[]; baseline_macro_f1?: number; repeats?: number; pairs?: { features: [string, string]; mean_abs_interaction: number }[];
  models?: string[]; pairwise_agreement?: number[][]; unanimous_share?: number; examples?: { row: number; true_label: string; majority_share: number; votes: Record<string, { class: string; confidence: number }> }[];
}
const TOP = 20;

function GlobalResultView({ method, r }: { method: Method; r: GlobalResult }) {
  const [cls, setCls] = useState("");
  if (method === "shap_global") {
    const list = (cls ? r.per_class?.[cls] : r.overall) ?? [];
    const top = list.slice(0, TOP);
    return (
      <ChartPanel title="Feature importance" description={`Mean absolute SHAP value over ${count(r.rows)} rows, in ${r.output_space}`} actions={<Select aria-label="Class" className="w-40" value={cls} onChange={setCls} clearable="All classes" options={Object.keys(r.per_class ?? {}).map((c) => ({ value: c, label: c }))} />} footer={r.caution} table={{ columns: ["Feature", "Mean |SHAP|"], rows: list.map((f) => [f.feature, number(f.mean_abs_shap)]) }}>
        <Chart label="Mean absolute SHAP value per feature" height={barHeight(top.length)} option={bars(top.map((f) => ({ name: f.feature, value: f.mean_abs_shap, color: cls ? classColor(cls) : SERIES[0] })), { format: (v) => number(v, 3), labelWidth: 180 })} />
      </ChartPanel>
    );
  }
  if (method === "permutation") {
    const top = (r.features ?? []).slice(0, TOP);
    return (
      <ChartPanel title="Loss of macro F1 without the feature" description={`Baseline ${score(r.baseline_macro_f1)} on ${count(r.rows)} rows, ${r.repeats} repetitions`} footer={r.caution} table={{ columns: ["Feature", "Macro F1 lost", "Std. deviation"], rows: (r.features ?? []).map((f) => [f.feature, number(f.macro_f1_drop), number(f.std)]) }}>
        <Chart label="Loss of macro F1 per shuffled feature" height={barHeight(top.length)} option={bars(top.map((f) => ({ name: f.feature, value: f.macro_f1_drop, note: `Standard deviation ${number(f.std, 2)}` })), { format: (v) => number(v, 3), labelWidth: 180, diverging: top.some((f) => f.macro_f1_drop < 0) })} />
      </ChartPanel>
    );
  }
  if (method === "interactions") {
    const top = (r.pairs ?? []).slice(0, TOP);
    return (
      <ChartPanel title="Strongest interactions" description={`Mean absolute interaction over ${count(r.rows)} rows, in ${r.output_space}`} footer={r.caution} table={{ columns: ["Pair", "Interaction"], rows: (r.pairs ?? []).map((p) => [p.features.join(" with "), number(p.mean_abs_interaction)]) }}>
        <Chart label="Strongest feature interactions" height={barHeight(top.length)} option={bars(top.map((p) => ({ name: p.features.join(" × "), value: p.mean_abs_interaction })), { format: (v) => number(v, 3), labelWidth: 290 })} />
      </ChartPanel>
    );
  }
  return (
    <div className="space-y-5">
      <MetricRow className="xl:grid-cols-3"><Metric label="All models agree" value={percent(r.unanimous_share, 1)} note={`of ${count(r.rows)} validation rows`} /><Metric label="Models compared" value={count(r.models?.length)} /><Metric label="Rows with different answers" value={percent(1 - (r.unanimous_share ?? 1), 1)} /></MetricRow>
      <ChartPanel title="Agreement between two models" description="Share of rows with the same predicted class"><Chart label="Agreement between pairs of models" height={150 + (r.models?.length ?? 0) * 32} option={heat(r.models ?? [], r.models ?? [], r.pairwise_agreement ?? [], { min: 0.7 })} /></ChartPanel>
      <Panel title="Rows without agreement" description="Validation rows with the smallest majority" flush><div tabIndex={0} className="max-h-[32rem] overflow-y-auto">
        <Table label="Rows where models disagree" rows={r.examples} rowKey={(e) => e.row} columns={[{ key: "row", header: "Row", align: "right", className: "w-20", cell: (e) => count(e.row) }, { key: "label", header: "True label", cell: (e) => <ClassTag name={e.true_label} /> }, { key: "share", header: "Largest group", align: "right", cell: (e) => percent(e.majority_share, 0) },
          { key: "votes", header: "Answers", className: "max-w-none", cell: (e) => { const votes = new Map<string, number>(); Object.values(e.votes).forEach((v) => votes.set(v.class, (votes.get(v.class) ?? 0) + 1)); return <span className="flex flex-wrap gap-x-4 gap-y-1">{[...votes].sort((a, b) => b[1] - a[1]).map(([c, n]) => <span key={c} className="flex items-center gap-1.5"><ClassTag name={c} /><span className="text-xs text-dim">{n} {n === 1 ? "model" : "models"}</span></span>)}</span>; } }]} /></div></Panel>
    </div>
  );
}

export function GlobalExplanations({ model }: { model: Pick<Schemas["ModelOut"], "id" | "name" | "version" | "algorithm"> }) {
  const [method, setMethod] = useState<Method>("shap_global");
  const [job, setJob] = useState<string>();
  const list = useGet("/api/v1/explanations", { params: { query: { model_version_id: model.id, method, page_size: 1 } } });
  const id = list.data?.items[0]?.method === method ? list.data.items[0].id : undefined;
  const full = useGet("/api/v1/explanations/{explanation_id}", { params: { path: { explanation_id: id ?? "" } } }, { enabled: Boolean(id) });
  const make = useAction(() => unwrap(api().POST("/api/v1/explanations/models", { body: { model_version_id: model.id, method } })), { refresh: ["/jobs"], onSuccess: (j) => setJob(j.id) });
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Segmented label="Method" value={method} onChange={(m) => { setMethod(m); setJob(undefined); }} options={Object.entries(METHODS).map(([value, m]) => ({ value: value as Method, label: m.label }))} />
        {id && <span className="flex items-center gap-3 text-xs text-dim">Calculated <Time at={full.data?.created_at} /> in {seconds(full.data?.seconds)}<Button size="sm" busy={make.isPending} onClick={() => make.mutate()}>Calculate again</Button></span>}
      </div>
      <p className="max-w-3xl text-sm text-dim">{METHODS[method].text}</p>
      <JobStatus id={job} title={METHODS[method].label} onEnd={() => list.refetch()} />
      {id ? <Query query={full}>{(e) => <GlobalResultView key={e.id} method={method} r={e.result as unknown as GlobalResult} />}</Query>
        : list.data && <Panel><Empty icon={<Sparkles />} title="Not calculated for this model" action={<Button variant="primary" busy={make.isPending} disabled={Boolean(job)} onClick={() => make.mutate()}><Sparkles />Calculate</Button>}>This runs in the background and can take a few minutes. The result is kept with the model version.</Empty></Panel>}
    </div>
  );
}

export function ExplanationsPage() {
  const url = useUrlState();
  const names = useNames();
  const paging = usePaging(url, { sort: "created_at", size: 10 });
  const classifiers = names.models.filter((m) => m.kind !== "anomaly");
  const model = classifiers.find((m) => m.id === url.get("model")) ?? classifiers.find((m) => m.active_slots.includes("flow-classifier")) ?? classifiers[0];
  const method = url.get("method") ?? "shap";
  const recent = useGet("/api/v1/explanations", { params: { query: { ...paging, method } } });
  return (
    <>
      <PageHeader title="Explainable AI" description="What models pay attention to, for all rows and for single predictions. Explanations describe the model. They do not prove intent or cause." />
      <Field label="Model" className="max-w-sm">{(p) => <Select {...p} value={model?.id} onChange={(v) => url.set({ model: v })} options={classifiers.map((m) => ({ value: m.id, label: `${m.name} v${m.version}`, hint: `${humanise(m.algorithm)}${m.active_slots.length ? ", deployed" : ""}` }))} />}</Field>
      {model ? <GlobalExplanations key={model.id} model={model} /> : <Panel><Empty title="No classifier is registered" /></Panel>}
      <Panel title="Explained predictions" description="Explain a prediction from a scored row or from the Flow Inspector" flush actions={<Segmented label="Method of stored explanations" value={method} onChange={(m) => url.set({ method: m })} options={[{ value: "shap", label: "SHAP" }, { value: "lime", label: "LIME" }]} />}>
        <PagedTable label="Explained predictions" query={recent} url={url} paging={paging} rowKey={(e) => e.id} href={(e) => `/predictions/${e.prediction_id}`} noun="explanations" empty={<Empty title="No prediction has been explained with this method" />}
          columns={[{ key: "prediction", header: "Prediction", cell: (e) => <span className="font-medium text-ink">Prediction {e.prediction_id}</span> }, { key: "method", header: "Method", cell: (e) => e.method.toUpperCase() }, { key: "model", header: "Model", cell: (e) => names.model(e.model_version_id) ?? "…" }, { key: "seconds", header: "Time needed", align: "right", cell: (e) => seconds(e.seconds), from: "md" }, { key: "at", header: "Calculated (UTC)", sort: "created_at", cell: (e) => <Time at={e.created_at} className="text-xs" />, from: "lg" }]} />
      </Panel>
    </>
  );
}

/* ---------------------------------------------------------------- anomalies */

export interface Observation { feature: string; value: number; direction: string; distance: number; reference_median: number; reference_p01: number; reference_p99: number }

export function AnomalyList() {
  const url = useUrlState();
  const names = useNames();
  const paging = usePaging(url, { sort: "created_at" });
  const flagged = url.get("show") !== "all";
  const list = useGet("/api/v1/anomalies", { params: { query: { ...paging, flagged: flagged ? true : undefined, detector_id: url.get("detector"), run_id: url.get("run") } } });
  return (
    <>
      <PageHeader title="Anomaly Investigation" description="Records that differ from benign training traffic. Unusual is not the same as malicious: a score has no upper limit and is not a probability." />
      <Panel title={flagged ? "Records above the threshold" : "All scored records"} flush actions={<FilterBar url={url} keys={["detector", "run"]}>
        <Segmented label="Records" value={flagged ? "flagged" : "all"} onChange={(v) => url.set({ show: v === "all" ? "all" : null })} options={[{ value: "flagged", label: "Unusual" }, { value: "all", label: "All" }]} />
        <FilterSelect url={url} name="detector" all="All detectors" options={names.models.filter((m) => m.kind === "anomaly").map((m) => ({ value: m.id, label: `${m.name} v${m.version}` }))} /></FilterBar>}>
        <PagedTable label="Anomalies" query={list} url={url} paging={paging} rowKey={(a) => a.id} href={(a) => `/anomalies/${a.id}`} noun="records" empty={<Empty title="No unusual record">Score a file with the anomaly detector, or analyse a packet capture.</Empty>}
          columns={[
            { key: "id", header: "Record", cell: (a) => <span className="font-medium text-ink">{a.flow_id ? `Flow ${a.flow_id}` : `File row ${count(a.row)}`}</span> },
            { key: "score", header: "Score", sort: "score", align: "right", cell: (a) => <span className="text-ink">{number(a.score)}</span> }, { key: "threshold", header: "Threshold", align: "right", cell: (a) => number(a.threshold) },
            { key: "flag", header: "Result", cell: (a) => (a.is_anomaly ? <Badge tone="warn">Unusual</Badge> : <Badge>Usual</Badge>) },
            { key: "observations", header: "Most unusual", cell: (a) => <span className="block truncate text-xs">{(a.observations as unknown as Observation[]).slice(0, 2).map((o) => `${o.feature} ${o.direction} normal`).join(", ") || "See the comparison"}</span>, from: "lg" },
            { key: "detector", header: "Detector", cell: (a) => names.model(a.detector_id) ?? "…", from: "xl" }, { key: "at", header: "Scored (UTC)", sort: "created_at", cell: (a) => <Time at={a.created_at} className="text-xs" />, from: "xl" },
          ]} />
      </Panel>
    </>
  );
}

interface Compared { score: number; threshold: number; is_anomaly: boolean; reference: string; note: string; detector: { id: string; name: string; version: number }; features: { feature: string; value: number | null; position: string; reference: Record<"p01" | "p05" | "p25" | "p50" | "p75" | "p95" | "p99", number> }[] }

export function AnomalyCompare({ id }: { id: number }) {
  const q = useGet<"/api/v1/anomalies/{result_id}/comparison", Compared>("/api/v1/anomalies/{result_id}/comparison", { params: { path: { result_id: id } } });
  const rank = (p: string) => (p.startsWith("within") ? 1 : 0);
  return (
    <Panel title="Comparison with benign traffic" description={q.data ? `Reference: ${q.data.reference}. The dot is this record` : undefined} flush>
      <Query query={q}>{(d) => <Table label="Comparison with the benign reference" rows={[...d.features].sort((a, b) => rank(a.position) - rank(b.position))} rowKey={(f) => f.feature} columns={[
        { key: "feature", header: "Feature", cell: (f) => <span className="text-ink">{f.feature}</span> }, { key: "value", header: "This record", align: "right", cell: (f) => <span className="text-ink">{number(f.value)}</span> }, { key: "median", header: "Median", align: "right", cell: (f) => number(f.reference.p50), from: "md" },
        { key: "range", header: "Benign range, p1 to p99", align: "right", cell: (f) => `${number(f.reference.p01)} to ${number(f.reference.p99)}`, from: "lg" },
        { key: "strip", header: "Position", className: "min-w-44", cell: (f) => <QuantileStrip value={f.value} q={{ low: f.reference.p01, q1: f.reference.p25, median: f.reference.p50, q3: f.reference.p75, high: f.reference.p99 }} /> },
        { key: "position", header: "Result", cell: (f) => (f.position.startsWith("within") ? <span className="text-xs text-dim">Within range</span> : <Badge tone="warn">{humanise(f.position)}</Badge>) },
      ]} />}</Query>
    </Panel>
  );
}

export function AnomalyDetail() {
  const { id } = useParams<{ id: string }>();
  const names = useNames();
  const q = useGet("/api/v1/anomalies/{result_id}", { params: { path: { result_id: Number(id) } } });
  useCrumb(q.data ? `Record ${q.data.id}` : undefined);
  return (
    <Query query={q} rows={8}>{(a) => (
      <>
        <PageHeader title={a.flow_id ? `Unusual flow ${a.flow_id}` : `File row ${count(a.row)}`} meta={<>{a.is_anomaly ? <Badge tone="warn">Unusual</Badge> : <Badge>Usual</Badge>}<TextLink href={`/models/${a.detector_id}`}>{names.model(a.detector_id) ?? "Detector"}</TextLink><span>Scored <Time at={a.created_at} /> UTC</span></>}
          actions={<>{a.prediction_id && !a.flow_id && <Button asChild><Link href={`/predictions/${a.prediction_id}`}>Open the prediction</Link></Button>}{a.flow_id && <><Button asChild><Link href={`/flows/${a.flow_id}`}>Open the flow</Link></Button><CaseButton variant="primary" targets={[{ kind: "flow", id: a.flow_id }]} suggestedTitle={`Unusual flow ${a.flow_id}`} suggestedSeverity="low" /></>}</>} />
        <Notice>A score above the threshold means that the record is unlike benign training traffic. It says nothing about how likely an attack is.</Notice>
        <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-[20rem_minmax(0,1fr)]">
          <Panel title="Score"><p className="text-2xl font-semibold">{number(a.score)}</p><p className="text-xs text-dim">Threshold {number(a.threshold)}</p>
            <div className="mt-4"><Facts items={[{ label: "Difference", value: `${a.score >= a.threshold ? "+" : ""}${number(a.score - a.threshold)}` }, { label: "Record", value: a.flow_id ? <TextLink href={`/flows/${a.flow_id}`}>Flow {a.flow_id}</TextLink> : `Row ${count(a.row)}` }, a.prediction_id ? { label: "Class prediction", value: <TextLink href={`/predictions/${a.prediction_id}`}>Prediction {a.prediction_id}</TextLink> } : null]} /></div></Panel>
          <AnomalyCompare id={a.id} />
        </div>
        <FeatureValues features={a.features} />
      </>
    )}</Query>
  );
}
