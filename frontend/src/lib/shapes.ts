/**
 * Shapes of answers that the OpenAPI description only calls "object".
 * Each one was written from a recorded answer (docs/API_EXAMPLES.md) and the code that builds it.
 */
import type { Schemas } from "./api";

export type Counts = Record<string, number>;
export interface ModelRef { id: string; name: string; version: number }

export interface AttackDetection { f1: number | null; recall: number | null; precision: number | null; records: number; true_positives: number; false_positives: number; true_negatives: number; false_negatives: number; false_positive_rate: number | null }
export interface ValidationBrief { id: string; name: string; kind: string; evaluation_type: string; completed_at: string; candidates: { candidate: string; attack_detection: AttackDetection }[] }

export interface Overview {
  generated_at: string;
  counting_rules: string;
  traffic: { flows: number; wire_bytes: number; packets: number; not_scored: number; by_origin: Record<string, { flows: number; wire_bytes: number; packets: number; not_scored: number }>; stored_captures: number };
  predictions: { scored_flows: number; predicted_normal: number; predicted_malicious: number; classes: Counts; note: string };
  anomalies: { scored: number; flagged: number };
  suspicious_flows: number;
  detections_by_source: Counts;
  alerts: { total: number; by_status: Counts; by_severity: Counts; groups: number; recent: Schemas["AlertOut"][] };
  investigations: { open: number; by_status: Counts };
  incidents: { open: number; by_status: Counts };
  monitoring: { live: boolean; session_id: string | null; interface: string | null; last_live_session_at: string | null };
  datasets: { files: number; rows: number; predicted_classes: Counts; note: string };
  models: { slot: string; model_version_id: string; name: string; version: number; evaluations: Record<string, Partial<Record<"accuracy" | "macro_f1" | "benign_false_positive_rate" | "attack_detection_rate" | "roc_auc", number>>> }[];
  validations: ValidationBrief[];
}

export interface Trends {
  interval: "minute" | "hour" | "day" | "week";
  counting_rules: string;
  traffic: { at: string; flows: number; wire_bytes: number; packets: number }[];
  predictions: { at: string; class: string; flows: number }[];
  anomalies: { at: string; scored: number; flagged: number }[];
  detections: { at: string; source: string; severity: string; count: number }[];
  alerts: { at: string; severity: string; count: number }[];
}
export interface DetectionStatistics {
  frequency: { source: string; detection_type: string; severity: string; count: number; first: string; last: string }[];
  alert_status_by_source: Record<string, Counts>;
  top_sources: { address: string; alerts: number }[];
  top_destinations: { address: string; alerts: number }[];
  largest_groups: { id: string; title: string; severity: string; alerts: number; first_occurrence: string; last_occurrence: string }[];
}
export interface CaseStatistics { total: number; by_status: Counts; by_severity: Counts; mean_hours_to_resolve: number | null }
export interface ModelObservations { operational: { model_version_id: string; name: string; version: number; flows: number; mean_confidence: number; predicted_malicious: number; low_confidence: number; analyst_verdicts: Counts }[]; note: string }

export interface Histogram { edges: number[]; counts: number[] }
export interface TrafficDetails {
  packets?: number; wire_bytes?: number; duration_seconds?: number; packets_per_second?: number; bits_per_second?: number; file_truncated?: boolean; reader_error?: string | null;
  packet_limit_reached?: boolean; undecodable_packets?: number; undecodable_reasons?: Counts; link_types?: string[]; flows_sha256?: string;
  flows?: { scored: number; stored: number; not_scored: Counts; terminations: Counts; flow_limit_reached: boolean; active?: number; evicted?: number };
  models?: { classifier: ModelRef | null; anomaly_detector: ModelRef | null };
  timeline?: { packets: number[]; starts_at: string; seconds_per_point: number };
  transport_protocols?: Counts; network_protocols?: Counts; top_addresses_by_bytes?: Counts;
  predictions?: { predicted_classes: Counts; anomalies?: { scored: number; flagged: number }; confidence_histogram?: Histogram; imputed_values?: Counts; mean_latency_ms_per_row?: number };
  detections?: { detections: Counts; severities: Counts; new_alerts: number; error?: string };
  [key: string]: unknown;
}

/** One comparison, or a group of conditions. The same language serves rules, hunting and ground truth labels. */
export interface Leaf { field: string; op: string; value?: unknown }
export type Condition = Leaf | { all: Condition[] } | { any: Condition[] } | { not: Condition };
export interface FieldInfo { field: string; type: string; operators: string[]; description: string }
export interface WindowCondition { metric: string; field?: string | null; op: string; value: number }
export interface FlowDefinition { kind: "flow"; match: Condition }
export interface WindowDefinition { kind: "window"; filter: Condition | null; group_by: string[]; window_seconds: number; step_seconds: number | null; conditions: WindowCondition[] }
export type RuleDefinition = FlowDefinition | WindowDefinition;
export interface RuleFields {
  fields: FieldInfo[];
  operators: Record<string, string>;
  window: Record<string, unknown> & { group_by: string[]; distinct_fields: string[] };
  limits: { depth: number; conditions: number; list_values: number; test_flows: number };
  transitions: Record<string, string[]>;
  missing_values: string;
  examples: { flow: FlowDefinition; window: WindowDefinition };
}
export interface HuntFields { entities: Record<string, { fields: FieldInfo[]; sort: string[] }>; operators: Record<string, string>; max_export: number }

export interface GraphNode { data: { id: string; label: string; [k: string]: unknown } }
export interface GraphEdge { data: { id: string; source: string; target: string; [k: string]: unknown } }
export interface TopologyNode { id: string; label: string; host_id: number | null; hostnames: string[]; mac_addresses: string[]; flows: number; wire_bytes: number; detections: number; highest_severity: string | null }
export interface TopologyEdge { id: string; source: string; target: string; flows: number; packets: number; wire_bytes: number; protocols: string[]; first_seen: string; last_seen: string; detections: number; suspicious_flows: number; highest_severity: string | null; sample_flow_ids: number[] }
export interface Topology { elements: { nodes: { data: TopologyNode }[]; edges: { data: TopologyEdge }[] }; total_edges: number; shown_edges: number; truncated: boolean; note: string; context: { capture_id: string | null; session_id: string | null } }
export interface Connections { start: { kind: string; id: string }; elements: { nodes: GraphNode[]; edges: GraphEdge[] }; limit_per_kind: number; truncated: string[] }

export interface TimelineEntry { category: string; action: string; title: string; severity: string | null; occurred_at: string; recorded_at: string; record_id: string; case_id: string | null; alert_id: string | null; detection_id: number | null; origin: string | null; case_reference: string | null; time_meaning: string }

export interface ClassMetrics { class: string; precision: number | null; recall: number | null; f1: number | null; fpr: number | null; support: number; reliable: boolean; never_predicted?: boolean; pr_auc?: number | null }
export interface Confusion { classes: string[]; rows_true_columns_predicted: number[][] }

export interface ComparedModel { name: string; version: number; target: string; classes: string[]; model_version_id: string }
export interface ComparisonResult {
  baseline: ComparedModel; candidate: ComparedModel;
  level: string; notes: string[]; changed: number; agreement: number; compared_records: number; same_model: boolean; same_feature_schema: boolean;
  transitions: { from: string; to: string; records: number }[]; confidence: { note: string; records: number; mean_change: number | null; largest_change: number | null };
}
