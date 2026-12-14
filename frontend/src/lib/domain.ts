/** Names and colours of the platform's own vocabulary. Values come from the API; only their presentation is decided here. */

export const SEVERITIES = ["critical", "high", "medium", "low", "info"] as const;
export type Severity = (typeof SEVERITIES)[number];
export const SEVERITY_COLOR: Record<string, string> = { critical: "#f0506e", high: "#f5853f", medium: "#e5b93c", low: "#5aa9e6", info: "#8494a0" };

/** A class keeps its colour on every chart. Order checked for colour vision deficiencies on the panel surface. */
const CLASS_COLOR: Record<string, string> = {
  Benign: "#51636e", DoS: "#2fa3c7", DDoS: "#d28e05", Botnet: "#9887ef", Portscan: "#0aac23", Bruteforce: "#e24d8b", Webattack: "#338ced", Infiltration: "#e76624", Attack: "#e76624", attack: "#e76624",
};
export const classColor = (name: string) => CLASS_COLOR[name] ?? CLASS_COLOR[Object.keys(CLASS_COLOR).find((c) => name.startsWith(`${c}-`)) ?? ""] ?? "#8494a0";
export const CLASS_ORDER = ["Benign", "DoS", "DDoS", "Botnet", "Portscan", "Bruteforce", "Webattack", "Infiltration"];

/** For series without a meaning of their own, in this fixed order. */
export const SERIES = ["#2fa3c7", "#d28e05", "#9887ef", "#0aac23", "#e24d8b", "#338ced", "#e76624"];

export const SOURCES: Record<string, { label: string; color: string; hint: string }> = {
  model: { label: "Classifier", color: "#2fa3c7", hint: "A class predicted by the active model" },
  anomaly: { label: "Anomaly detector", color: "#d28e05", hint: "Unusual compared with benign training traffic" },
  flow_rule: { label: "Flow rule", color: "#9887ef", hint: "An analyst rule for single flows" },
  window_rule: { label: "Window rule", color: "#0aac23", hint: "An analyst rule for a group of flows in time" },
  behaviour: { label: "Behaviour check", color: "#e24d8b", hint: "A built-in heuristic, not a signature" },
  statistic: { label: "Traffic statistic", color: "#338ced", hint: "Describes traffic and never creates alerts" },
};

export const ORIGINS: Record<string, { label: string; tone: "accent" | "blue" | "neutral" | "good" }> = {
  capture: { label: "Capture", tone: "neutral" },
  live: { label: "Live", tone: "good" },
  replay: { label: "Replay", tone: "blue" },
  dataset: { label: "Dataset", tone: "accent" },
  reanalysis: { label: "Re-analysis", tone: "blue" },
  single: { label: "Single record", tone: "neutral" },
  batch: { label: "Batch", tone: "neutral" },
};

export const ALERT_STATUSES = ["new", "acknowledged", "investigating", "resolved", "false_positive"] as const;
export const CASE_STATUSES = ["open", "in_progress", "contained", "resolved", "closed"] as const;

export const optionsOf = (values: readonly string[], label: (v: string) => string) => values.map((value) => ({ value, label: label(value) }));

export const DETECTION_TYPE_NAMES = (type: string) => type.replace(/^(class|model|anomaly|rule|behaviour|builtin)[:/]/, "");
