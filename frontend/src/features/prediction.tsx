"use client";

import { Sparkles, ThumbsUp } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo, useState } from "react";

import { Chart } from "@/components/charts/chart";
import { barHeight, bars } from "@/components/charts/options";
import { Table } from "@/components/data-table";
import { ClassTag, TextLink, Time } from "@/components/domain";
import { useCrumb } from "@/components/shell/shell";
import { Button } from "@/components/ui/button";
import { Badge, Empty, Facts, Loading, Metric, MetricRow, Notice, PageHeader, Panel, Query, Segmented, ShareBar, Tabs } from "@/components/ui/display";
import { Input, SearchInput, Select } from "@/components/ui/form";
import { CaseButton } from "@/components/workflow";
import { api, unwrap, useAction, useGet, type Schemas } from "@/lib/api";
import { classColor } from "@/lib/domain";
import { count, entries, humanise, number, percent, seconds } from "@/lib/format";
import { useUrlState } from "@/lib/hooks";

type Prediction = Schemas["PredictionOut"];
export interface LocalClass { class: string; probability: number; base_value?: number; model_output?: number; fidelity_r2?: number; contributions: { feature: string; value: number | null; contribution: number; condition?: string }[] }
interface LocalResult { predicted: string; classes: LocalClass[]; output_space: string; explainer: string; caution: string; imputed_features: string[] }

export function Probabilities({ values, predicted }: { values: Record<string, number>; predicted: string }) {
  return (
    <ul className="space-y-2.5">
      {entries(values).map(([name, p]) => (
        <li key={name}>
          <div className="mb-1 flex items-center justify-between gap-3"><ClassTag name={name} /><span className={name === predicted ? "text-sm font-medium num" : "text-sm text-dim num"}>{percent(p, 2)}</span></div>
          <ShareBar share={p} color={classColor(name)} />
        </li>
      ))}
    </ul>
  );
}

/** Push (towards the class) and pull (away from it) of single features, as one labelled bar each. */
export function Contributions({ result, method }: { result: LocalResult; method: "shap" | "lime" }) {
  const [name, setName] = useState(result.classes[0]?.class);
  const c = result.classes.find((x) => x.class === name) ?? result.classes[0];
  const option = useMemo(() => bars((c?.contributions ?? []).map((x) => ({ name: x.condition ?? `${x.feature} = ${number(x.value)}`, value: x.contribution, color: x.contribution >= 0 ? "#2fa3c7" : "#d28e05", note: x.contribution >= 0 ? `Pushes towards ${c.class}` : `Pushes away from ${c.class}` })), { diverging: true, format: (v) => number(v, 3), labelWidth: 230 }), [c]);
  if (!c) return <Empty title="The explanation has no contributions" />;
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-dim">
        <Select aria-label="Explained class" className="w-44" value={c.class} onChange={setName} options={result.classes.map((x) => ({ value: x.class, label: x.class, hint: `${percent(x.probability, 1)} probability` }))} />
        <span className="flex items-center gap-1.5"><i className="size-2 rounded-[2px] bg-[#2fa3c7]" />Towards {c.class}</span><span className="flex items-center gap-1.5"><i className="size-2 rounded-[2px] bg-[#d28e05]" />Away from {c.class}</span>
      </div>
      <Chart label={`Contribution of features to ${c.class}`} height={barHeight(c.contributions.length) + 16} option={option} />
      <Facts columns={2} items={[
        { label: "Horizontal axis", value: `Contribution in ${result.output_space}` }, { label: "Method", value: result.explainer },
        method === "shap" ? { label: "Starting value", value: number(c.base_value) } : { label: "Fit of the local model (R²)", value: number(c.fidelity_r2, 3) },
        method === "shap" ? { label: "Model output", value: number(c.model_output) } : { label: "Probability of the class", value: percent(c.probability, 2) },
      ]} />
      {method === "lime" && (c.fidelity_r2 ?? 1) < 0.3 && <Notice kind="warn" className="mt-3">The simple model behind LIME fits poorly around this record, so treat these values with care.</Notice>}
      <p className="mt-3 text-xs text-dim">{result.caution}</p>
    </div>
  );
}

/** Stored explanations of one prediction. They are calculated on request and kept with the model version. */
export function ExplainPrediction({ predictionId }: { predictionId: number }) {
  const [method, setMethod] = useState<"shap" | "lime">("shap");
  const stored = useGet("/api/v1/explanations", { params: { query: { prediction_id: predictionId, page_size: 20 } } });
  const found = stored.data?.items.find((e) => e.method === method);
  const full = useGet("/api/v1/explanations/{explanation_id}", { params: { path: { explanation_id: found?.id ?? "" } } }, { enabled: Boolean(found) });
  const make = useAction(() => unwrap(api().POST("/api/v1/explanations/predictions", { body: { prediction_id: predictionId, method, top: 15 } })), { refresh: ["/explanations"] });
  return (
    <Panel title="Why this prediction" description="Contribution of single features to the model's output" actions={<Segmented label="Method" value={method} onChange={setMethod} options={[{ value: "shap", label: "SHAP" }, { value: "lime", label: "LIME" }]} />}>
      {found ? full.data ? (
        <>
          <Contributions key={full.data.id} method={method} result={full.data.result as unknown as LocalResult} />
          <div className="mt-3 flex items-center justify-between gap-3 border-t pt-3 text-xs text-dim"><span>Calculated in {seconds(full.data.seconds)}, <Time at={full.data.created_at} /> UTC</span><CaseButton size="sm" variant="ghost" label="Use as evidence" evidence={{ kind: "explanation", id: full.data.id }} suggestedTitle={`Prediction ${predictionId}`} /></div>
        </>
      ) : <Loading rows={8} /> : make.isPending ? <div><p className="mb-3 text-sm text-dim">Calculating. This takes a few seconds.</p><Loading rows={6} /></div> : (
        <Empty icon={<Sparkles />} title={`No ${method.toUpperCase()} explanation yet`} action={<Button variant="primary" onClick={() => make.mutate()} disabled={!stored.data}><Sparkles />Explain with {method.toUpperCase()}</Button>}>
          {method === "shap" ? "SHAP shares the difference from the average output among the features." : "LIME fits a simple model around this one record and shows its weights."}
        </Empty>
      )}
    </Panel>
  );
}

interface Opinion { model_version_id: string; name: string; version: number; predicted: string; confidence: number; probabilities: Record<string, number> }

export function Disagreement({ predictionId }: { predictionId: number }) {
  const [asked, setAsked] = useState(false);
  const q = useGet<"/api/v1/inference/predictions/{prediction_id}/disagreement", { agree: boolean; models: Opinion[] }>("/api/v1/inference/predictions/{prediction_id}/disagreement", { params: { path: { prediction_id: predictionId } } }, { enabled: asked });
  return (
    <Panel title="Opinion of the other models" description="Registered models with the same features and classes" flush={asked}>
      {!asked ? <Empty title="Not compared yet" action={<Button onClick={() => setAsked(true)}>Ask the other models</Button>}>Every comparable model scores this record once.</Empty> : (
        <Query query={q}>{(d) => (
          <>
            <p className="border-b px-4 py-2.5 text-sm">{d.agree ? "All models agree on the class." : `The models disagree: ${[...new Set(d.models.map((m) => m.predicted))].join(", ")}.`}</p>
            <Table label="Predictions of other models" rows={d.models} rowKey={(m) => m.model_version_id} href={(m) => `/models/${m.model_version_id}`}
              columns={[{ key: "name", header: "Model", cell: (m) => <span className="text-ink">{m.name} v{m.version}</span> }, { key: "predicted", header: "Predicted class", cell: (m) => <ClassTag name={m.predicted} /> }, { key: "confidence", header: "Confidence", align: "right", cell: (m) => percent(m.confidence, 1) }]} />
          </>
        )}</Query>
      )}
    </Panel>
  );
}

const VERDICTS = [
  { value: "true_positive", label: "Correct: it is an attack" }, { value: "false_positive", label: "Wrong: it is normal" }, { value: "true_negative", label: "Correct: it is normal" }, { value: "false_negative", label: "Wrong: it is an attack" }, { value: "unsure", label: "Unsure" },
];

export function Feedback({ prediction }: { prediction: Prediction }) {
  const [verdict, setVerdict] = useState("");
  const [note, setNote] = useState("");
  const path = { params: { path: { prediction_id: prediction.id } } };
  const list = useGet("/api/v1/inference/predictions/{prediction_id}/feedback", path);
  const save = useAction(() => api().POST("/api/v1/inference/predictions/{prediction_id}/feedback", { ...path, body: { verdict: verdict as "unsure", note: note || null } }), { refresh: ["/inference/predictions", "/performance"], success: "Verdict saved", onSuccess: () => { setVerdict(""); setNote(""); } });
  const positive = prediction.predicted !== "Benign";
  return (
    <Panel title="Your verdict" description="Kept with the prediction. It never retrains a model">
      <div className="flex flex-wrap gap-2">
        <Select aria-label="Verdict" className="w-56" value={verdict} onChange={setVerdict} placeholder="Is the prediction right?" options={VERDICTS.filter((v) => v.value === "unsure" || (positive ? v.value.endsWith("positive") : v.value.endsWith("negative")))} />
        <Input aria-label="Note" placeholder="Note (optional)" value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} className="min-w-40 flex-1" />
        <Button variant="primary" disabled={!verdict} busy={save.isPending} onClick={() => save.mutate()}><ThumbsUp />Save</Button>
      </div>
      <ul className="mt-3 space-y-2">{list.data?.map((f) => <li key={f.id} className="text-sm"><Badge tone={f.verdict.startsWith("true") ? "good" : f.verdict === "unsure" ? "neutral" : "warn"}>{humanise(f.verdict)}</Badge><span className="ml-2 text-xs text-dim"><Time at={f.created_at} /></span>{f.note && <p className="mt-0.5 text-soft">{f.note}</p>}</li>)}</ul>
    </Panel>
  );
}

export function FeatureValues({ features, imputed = [], className }: { features: Record<string, number | null>; imputed?: string[]; className?: string }) {
  const [text, setText] = useState("");
  const rows = Object.entries(features).filter(([k]) => k.toLowerCase().includes(text.toLowerCase())).sort(([a], [b]) => a.localeCompare(b));
  return (
    <Panel title="Feature values" description={`${count(Object.keys(features).length)} inputs of the model${imputed.length ? `. ${imputed.length} missing values were replaced by the training median` : ""}`} className={className} actions={<SearchInput aria-label="Find a feature" placeholder="Find a feature" value={text} onChange={setText} className="w-44" />}>
      <dl tabIndex={0} className="grid max-h-[32rem] gap-x-8 overflow-y-auto sm:grid-cols-2 2xl:grid-cols-3">
        {rows.map(([k, v]) => <div key={k} className="flex items-baseline justify-between gap-3 border-b border-line/60 py-1.5"><dt className="truncate text-xs text-dim">{k}{imputed.includes(k) && <Badge tone="warn" className="ml-1.5">Median</Badge>}</dt><dd className="font-mono text-xs text-ink">{v === null ? "missing" : number(v, 8)}</dd></div>)}
      </dl>
    </Panel>
  );
}

export function PredictionDetail() {
  const { id } = useParams<{ id: string }>();
  const url = useUrlState();
  const prediction = useGet("/api/v1/inference/predictions/{prediction_id}", { params: { path: { prediction_id: Number(id) } } });
  const p = prediction.data;
  const model = useGet("/api/v1/ml/models/{model_id}", { params: { path: { model_id: p?.model_version_id ?? "" } } }, { enabled: Boolean(p) });
  const run = useGet("/api/v1/inference/runs/{run_id}", { params: { path: { run_id: p?.run_id ?? "" } } }, { enabled: Boolean(p) });
  const runHref = run.data?.source === "dataset" ? `/analysis/${run.data.id}` : run.data?.capture_id ? `/captures/${run.data.capture_id}` : undefined;
  useCrumb(p ? `Prediction ${p.id}` : undefined);
  return (
    <Query query={prediction} rows={8}>{(p) => (
      <>
        <PageHeader title={`Prediction ${p.id}`} meta={<><ClassTag name={p.predicted} confidence={p.confidence} /><span>{model.data && <TextLink href={`/models/${model.data.id}`}>{`${model.data.name} v${model.data.version}`}</TextLink>}</span><span>{runHref ? <TextLink href={runHref}>Row {count(p.row)} of the scoring run</TextLink> : `Row ${count(p.row)}`}</span><span><Time at={p.created_at} /> UTC</span></>}
          actions={p.flow_id ? <><Button asChild><Link href={`/flows/${p.flow_id}`}>Open the flow</Link></Button><CaseButton variant="primary" targets={[{ kind: "flow", id: p.flow_id }]} suggestedTitle={`${p.predicted} predicted for flow ${p.flow_id}`} /></> : undefined} />
        <MetricRow className="sm:grid-cols-2 xl:grid-cols-4">
          <Metric label="Predicted class" value={p.predicted} note="A prediction, not a confirmed attack" /><Metric label="Model confidence" value={percent(p.confidence, 1)} note="Of the predicted class" />
          <Metric label="Features used" value={count(Object.keys(p.features).length)} note={`${count(p.imputed_features.length)} replaced by the median`} /><Metric label="Target" value={humanise(model.data?.target)} note={model.data ? `${humanise(model.data.algorithm)}, ${model.data.feature_set} features` : undefined} />
        </MetricRow>
        <Tabs value={url.get("tab") ?? "explain"} onChange={(tab) => url.set({ tab })} items={[
          { value: "explain", label: "Explanation", content: <div className="grid items-start gap-5 xl:grid-cols-3"><div className="xl:col-span-2"><ExplainPrediction predictionId={p.id} /></div><div className="space-y-5"><Panel title="Class probabilities"><Probabilities values={p.probabilities} predicted={p.predicted} /></Panel><Feedback prediction={p} /></div></div> },
          { value: "features", label: "Feature values", content: <FeatureValues features={p.features} imputed={p.imputed_features} /> },
          { value: "models", label: "Other models", content: <Disagreement predictionId={p.id} /> },
        ]} />
      </>
    )}</Query>
  );
}

