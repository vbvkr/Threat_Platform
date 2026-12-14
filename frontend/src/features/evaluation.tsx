"use client";

import { useMemo, useState } from "react";

import { Chart, ChartPanel } from "@/components/charts/chart";
import { confusion, curves, histogram } from "@/components/charts/options";
import { Table, type Column } from "@/components/data-table";
import { ClassTag } from "@/components/domain";
import { Badge, Facts, Metric, MetricRow, Notice, Panel, Segmented } from "@/components/ui/display";
import { classColor, SERIES } from "@/lib/domain";
import { count, number, percent, score } from "@/lib/format";
import type { ClassMetrics, Confusion } from "@/lib/shapes";

interface LabelRow { label: string; support: number; reliable?: boolean; correct_rate?: number | null; flagged_as_attack_rate?: number | null; flagged_rate?: number | null }
interface Partial_ { rows?: number; accuracy?: number; macro_f1?: number; weighted_f1?: number; macro_precision?: number; macro_recall?: number; attack_detection_rate?: number; benign_false_positive_rate?: number; attack_precision?: number }
export interface Metrics extends Partial_ {
  macro_pr_auc?: number | null; roc_auc?: number; average_precision?: number; attack_share_of_rows?: number;
  per_class?: ClassMetrics[]; per_label?: LabelRow[]; low_support?: string[]; not_evaluated?: string[];
  pr_curves?: { class: string; recall: number[]; precision: number[]; average_precision: number }[];
  calibration?: { ece: number; log_loss: number; bins: { from: number; to: number; rows: number; accuracy: number; mean_confidence: number }[] };
  confusion_matrix?: Confusion; score_histogram?: { edges: number[]; benign: number[]; attack: number[] };
  latency?: { batch_rows: number; single_row_p95_ms: number; single_row_median_ms: number; batch_rows_per_second: number };
  novel_rows_only?: Partial_; natural_class_balance?: Partial_;
}

const weak = (reliable?: boolean) => reliable === false && <Badge tone="warn" title="Fewer than 30 rows, so this value is unstable">Few rows</Badge>;

const CLASS_COLUMNS: Column<ClassMetrics>[] = [
  { key: "class", header: "Class", cell: (c) => <span className="flex items-center gap-2"><ClassTag name={c.class} />{weak(c.reliable)}{c.never_predicted && <Badge tone="bad">Never predicted</Badge>}</span> },
  { key: "precision", header: "Precision", align: "right", cell: (c) => score(c.precision) },
  { key: "recall", header: "Recall", align: "right", cell: (c) => score(c.recall) },
  { key: "f1", header: "F1", align: "right", cell: (c) => <span className="font-medium text-ink">{score(c.f1)}</span> },
  { key: "fpr", header: "False positive rate", align: "right", cell: (c) => percent(c.fpr, 2), from: "md" },
  { key: "support", header: "Rows", align: "right", cell: (c) => count(c.support) },
];

const LABEL_COLUMNS: Column<LabelRow>[] = [
  { key: "label", header: "Original label", cell: (l) => <span className="flex items-center gap-2"><ClassTag name={l.label} />{weak(l.reliable)}</span> },
  { key: "flagged", header: "Flagged as attack", align: "right", cell: (l) => percent(l.flagged_as_attack_rate ?? l.flagged_rate, 1) },
  { key: "correct", header: "Correct class", align: "right", cell: (l) => percent(l.correct_rate, 1) },
  { key: "support", header: "Rows", align: "right", cell: (l) => count(l.support) },
];

export function ConfusionPanel({ matrix, className, columns }: { matrix: Confusion; className?: string; columns?: string[] }) {
  const n = matrix.classes.length;
  return (
    <ChartPanel className={className} title="Confusion matrix" description="Share of each true class. The diagonal is correct"
      table={{ columns: ["True class", ...(columns ?? matrix.classes)], rows: matrix.rows_true_columns_predicted.map((r, i) => [matrix.classes[i], ...r.map((v) => count(v))]) }}>
      <Chart label="Confusion matrix by true and predicted class" height={n > 10 ? 640 : 130 + n * 34} option={confusion(matrix.classes, matrix.rows_true_columns_predicted, columns)} />
    </ChartPanel>
  );
}

/** Every stored measurement of one evaluation. Nothing is calculated here except shares of the same counts. */
export function EvaluationView({ metrics: m, threshold }: { metrics: Metrics; threshold?: number }) {
  const [part, setPart] = useState<"all" | "novel" | "natural">("all");
  const curveItems = useMemo(() => (m.pr_curves ?? []).map((c) => ({ name: c.class, color: classColor(c.class), points: c.recall.map((r, i) => [r, c.precision[i]] as [number, number]) })), [m.pr_curves]);

  if (m.roc_auc !== undefined) {
    const h = m.score_histogram;
    return (
      <div className="space-y-5">
        <MetricRow className="xl:grid-cols-5">
          <Metric label="ROC AUC" value={score(m.roc_auc)} note="Ranking of attacks above benign" />
          <Metric label="Average precision" value={score(m.average_precision)} note={`Attacks are ${percent(m.attack_share_of_rows, 0)} of the rows`} />
          <Metric label="Attacks flagged" value={percent(m.attack_detection_rate)} note="At the chosen threshold" />
          <Metric label="Benign flagged" value={percent(m.benign_false_positive_rate, 2)} note="False positives at the threshold" />
          <Metric label="Time per record" value={`${number(m.latency?.single_row_median_ms, 3)} ms`} note="Median of single records" />
        </MetricRow>
        <Notice>An anomaly score says how unusual a record is compared with benign training traffic. It is not the probability of an attack.</Notice>
        <div className="grid items-start gap-5 xl:grid-cols-2">
          {h && <ChartPanel title="Anomaly scores" description="Rows per score interval. The line is the threshold" table={{ columns: ["Score from", "Benign", "Attack"], rows: h.edges.slice(0, -1).map((e, i) => [number(e), h.benign[i], h.attack[i]]) }}>
            <Chart label="Distribution of anomaly scores for benign and attack rows" height={300} option={histogram(h.edges, [{ name: "Benign", color: classColor("Benign"), counts: h.benign }, { name: "Attack", color: classColor("Attack"), counts: h.attack }], { name: "Anomaly score", mark: threshold !== undefined ? { at: threshold, label: `Threshold ${number(threshold)}` } : undefined })} />
          </ChartPanel>}
          <Panel title="Flagged share per original label" flush><div tabIndex={0} className="max-h-96 overflow-y-auto"><Table label="Flagged share per label" columns={LABEL_COLUMNS.filter((c) => c.key !== "correct")} rows={m.per_label} rowKey={(l) => l.label} /></div></Panel>
        </div>
      </div>
    );
  }

  const shown: Partial_ = part === "novel" ? (m.novel_rows_only ?? {}) : part === "natural" ? (m.natural_class_balance ?? {}) : m;
  const parts = [{ value: "all" as const, label: "All rows" }, ...(m.novel_rows_only ? [{ value: "novel" as const, label: "Novel rows" }] : []), ...(m.natural_class_balance ? [{ value: "natural" as const, label: "Natural balance" }] : [])];
  return (
    <div className="space-y-5">
      {parts.length > 1 && (
        <div className="flex flex-wrap items-center gap-3">
          <Segmented label="Rows that count" value={part} onChange={setPart} options={parts} />
          <p className="text-xs text-dim">{part === "novel" ? "Without rows that nearly equal a training row." : part === "natural" ? "Weighted back to the label frequencies of the whole collection, where benign traffic dominates." : `${count(m.rows)} rows, half of them benign.`}</p>
        </div>
      )}
      <MetricRow className="xl:grid-cols-7">
        <Metric label="Accuracy" value={score(shown.accuracy)} />
        <Metric label="Macro F1" value={score(shown.macro_f1)} note="Every class counts equally" />
        <Metric label="Weighted F1" value={score(shown.weighted_f1)} />
        <Metric label="Macro precision" value={score(shown.macro_precision)} />
        <Metric label="Macro recall" value={score(shown.macro_recall)} />
        <Metric label="Attacks detected" value={percent(shown.attack_detection_rate)} note="As any attack class" />
        <Metric label="False positive rate" value={percent(shown.benign_false_positive_rate, 2)} note="Benign rows flagged" />
      </MetricRow>
      {Boolean(m.low_support?.length || m.not_evaluated?.length) && <Notice kind="warn">{m.low_support?.length ? `Unstable because of few rows: ${m.low_support.join(", ")}. ` : ""}{m.not_evaluated?.length ? `No rows in this evaluation: ${m.not_evaluated.join(", ")}.` : ""}</Notice>}
      <div className="grid items-start gap-5 xl:grid-cols-2">
        {m.confusion_matrix && <ConfusionPanel matrix={m.confusion_matrix} />}
        {m.per_class && <Panel title="Results per class" flush><div tabIndex={0} className="max-h-[42rem] overflow-y-auto"><Table label="Results per class" columns={CLASS_COLUMNS} rows={m.per_class} rowKey={(c) => c.class} /></div></Panel>}
        {curveItems.length > 0 && (
          <ChartPanel title="Precision and recall" description={`Each class against the rest${m.macro_pr_auc != null ? `. Mean average precision ${score(m.macro_pr_auc)}` : ""}`} table={{ columns: ["Class", "Average precision"], rows: m.pr_curves!.map((c) => [c.class, score(c.average_precision)]) }}>
            <Chart label="Precision-recall curves per class" height={340} option={curves(curveItems, "Recall", "Precision")} />
          </ChartPanel>
        )}
        {m.calibration && (
          <ChartPanel title="Calibration" description={`Is the confidence honest? Expected calibration error ${score(m.calibration.ece)}`} table={{ columns: ["Confidence", "Rows", "Mean confidence", "Accuracy"], rows: m.calibration.bins.map((b) => [`${percent(b.from, 0)} to ${percent(b.to, 0)}`, b.rows, percent(b.mean_confidence), percent(b.accuracy)]) }}
            footer="On the dashed line, 80% confidence means that 80% of those predictions are correct.">
            <Chart label="Accuracy by confidence" height={300} option={curves([{ name: "Model", color: SERIES[0], points: m.calibration.bins.map((b) => [b.mean_confidence, b.accuracy]) }], "Mean confidence", "Accuracy", true)} />
          </ChartPanel>
        )}
      </div>
      <div className="grid items-start gap-5 xl:grid-cols-2">
        {m.per_label && <Panel title="Results per original label" description="How each attack variant is recognised" flush><div tabIndex={0} className="max-h-96 overflow-y-auto"><Table label="Results per original label" columns={LABEL_COLUMNS} rows={m.per_label} rowKey={(l) => l.label} /></div></Panel>}
        {m.latency && <Panel title="Speed" description="Measured on this computer with the stored artifact"><Facts items={[{ label: "Single record, median", value: `${number(m.latency.single_row_median_ms, 3)} ms` }, { label: "Single record, 95th percentile", value: `${number(m.latency.single_row_p95_ms, 3)} ms` }, { label: `Batches of ${count(m.latency.batch_rows)}`, value: `${count(m.latency.batch_rows_per_second)} rows per second` }]} /></Panel>}
      </div>
    </div>
  );
}

export const INDEPENDENCE: Record<string, { label: string; tone: "good" | "warn" | "neutral"; text: string }> = {
  held_out: { label: "Held out", tone: "good", text: "These rows were not used for training." },
  demonstration: { label: "Demonstration", tone: "warn", text: "Part of this data belongs to the training dataset. It shows how the model works and is not an independent evaluation." },
  independent: { label: "Independent", tone: "good", text: "No row of this data occurs in the training dataset." },
  unknown: { label: "Not checked", tone: "neutral", text: "Whether this data overlaps the training dataset is unknown." },
};
