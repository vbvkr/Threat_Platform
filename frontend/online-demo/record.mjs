// Records the answers of the running API for the public demonstration: node online-demo/record.mjs
// Only publish recordings of data that everyone may see. The network interfaces of this computer are never recorded.
import { writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { gzipSync } from "node:zlib";

import { answerFile, LISTS, listFile } from "../src/lib/online-demo.ts";

const API = `${process.env.API_URL ?? "http://127.0.0.1:8000"}/api/v1`;
const files = {};
const pages = { anomalies: new Set() };

async function read(path, query = {}) {
  const search = new URLSearchParams(Object.entries(query).filter(([, v]) => v !== undefined));
  const response = await fetch(`${API}${path}${search.size ? `?${search}` : ""}`);
  if (!response.ok) throw Object.assign(new Error(`${response.status} ${path}?${search}`), { status: response.status });
  return { search, body: await response.json() };
}
/** Records one answer. Records that do not exist (404) or do not apply (409, 422) stay out, as a visitor would see an error as well. */
async function keep(path, query) {
  try {
    const { search, body } = await read(path, query);
    files[answerFile(path, search)] = body;
    return body;
  } catch (error) {
    if (![404, 409, 422].includes(error.status)) throw error;
    console.log(`  left out: ${error.message}`);
  }
}
async function each(items, work, parallel = 6) {
  const queue = [...items];
  await Promise.all(Array.from({ length: parallel }, async () => { while (queue.length) await work(queue.shift()); }));
}
const lists = {};
for (const path of Object.keys(LISTS)) {
  const items = [];
  for (let page = 1, last = 1; page <= last; page++) {
    const { body } = await read(path, { page, page_size: 50, order: path === "/timeline" ? "desc" : undefined });
    items.push(...body.items);
    last = body.pages;
  }
  // Equal values are ordered by the primary key on the server. The timeline has none and keeps the order it was read in.
  if (path !== "/timeline") items.sort((a, b) => (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  lists[path] = items;
  files[listFile(path)] = items;
  console.log(`${path}: ${items.length}`);
}

for (const path of ["/analytics/cases", "/analytics/validations", "/captures/feature-compatibility", "/detections/policy", "/hunting/fields", "/ml/algorithms", "/ml/deployments", "/monitoring/availability", "/performance/active", "/reports/types", "/retention/policies", "/retention/usage", "/rules/fields"]) await keep(path);
files[answerFile("/monitoring/interfaces", new URLSearchParams())] = [];

const captures = lists["/captures"].map((c) => c.id);
const severities = ["low", "medium", "high", "critical"];
const sources = [...new Set(lists["/detections"].map((d) => d.source))];
const types = [...new Set(lists["/detections"].map((d) => d.detection_type))];
const scopes = [{}, { origin: "capture" }, { origin: "live" }, ...captures.flatMap((capture_id) => [{ capture_id }, { capture_id, origin: "capture" }])];
for (const scope of scopes) {
  await keep("/analytics/detections", scope);
  await keep("/analytics/models", scope);
  for (const interval of ["hour", "day", "week"]) await keep("/analytics/trends", { ...scope, interval });
  for (const filter of [{}, ...severities.map((severity) => ({ severity })), ...sources.map((source) => ({ source })), ...types.map((detection_type) => ({ detection_type })), ...sources.flatMap((source) => severities.map((severity) => ({ source, severity })))]) {
    await keep("/analytics/overview", { ...scope, ...filter });
    await keep("/analytics/trends", { ...scope, ...filter, interval: "auto" });
  }
}

const hosts = [...new Set(lists["/hosts"].map((h) => h.ip))];
const protocols = [...new Set(lists["/flows"].map((f) => f.protocol))];
for (const capture_id of captures) {
  for (const max_edges of [100, 250, 500]) for (const suspicious_only of [undefined, true]) for (const protocol of [undefined, ...protocols]) {
    await keep("/topology", { capture_id, max_edges, suspicious_only, protocol });
    if (max_edges === 100) for (const address of hosts) for (const depth of [1, 2, 3]) await keep("/topology", { capture_id, max_edges, suspicious_only, protocol, address, depth });
  }
  await keep(`/captures/${capture_id}`);
  const { packet_count } = lists["/captures"].find((c) => c.id === capture_id);
  for (let offset = 0; offset < packet_count; offset += 50) await keep(`/captures/${capture_id}/packets`, { offset, limit: 50 });
}

for (const d of lists["/datasets"]) {
  for (const part of ["", "/profile", "/compatibility", "/versions", "/splits"]) await keep(`/datasets/${d.id}${part}`);
  if (d.kind === "uploaded") for (let offset = 0; offset < d.current.row_count; offset += 25) await keep(`/datasets/${d.id}/preview`, { offset, limit: 25 });
  else await keep(`/datasets/${d.id}/preview`, { offset: 0, limit: 25 });
}
const splits = [...new Set(lists["/ml/models"].map((m) => m.split_id).filter(Boolean))];
for (const split_id of splits) {
  await keep(`/splits/${split_id}`);
  for (const target of ["class", "binary", "label"]) for (const feature_set of ["full", "capture"]) for (const subset of ["test", "validation"]) await keep("/ml/comparison", { split_id, target, feature_set, subset });
}
for (const slot of new Set(Object.values(files[answerFile("/ml/deployments", new URLSearchParams())]).flat().map((d) => d?.slot).filter(Boolean))) await keep(`/ml/deployments/${slot}/history`);
await each(lists["/ml/models"], async ({ id }) => {
  await keep(`/ml/models/${id}`);
  await keep(`/ml/models/${id}/evaluations`);
  await keep(`/ml/models/${id}/evaluations`, { subset: "dataset" });
  for (const days of [7, 30, 90, 365]) await keep(`/performance/models/${id}`, { days });
});
await each(lists["/ml/training-runs"], async ({ id }) => { await keep(`/ml/training-runs/${id}`); await keep(`/ml/training-runs/${id}/logs`); });
for (const run of lists["/inference/runs"]) {
  await keep(`/inference/runs/${run.id}`);
  if (run.status !== "completed" || run.source !== "dataset") continue;
  const rows = [];
  while (rows.length < run.row_count) rows.push(...(await read(`/inference/runs/${run.id}/rows`, { offset: rows.length, limit: 50 })).body.rows);
  files[answerFile(`/inference/runs/${run.id}/rows`, new URLSearchParams())] = rows;
}
await each(lists["/explanations"], ({ id }) => keep(`/explanations/${id}`));
await each(lists["/alert-groups"], ({ id }) => keep(`/alert-groups/${id}`));
await each(lists["/hosts"], async ({ id }) => { await keep(`/hosts/${id}`); await keep(`/hunting/connections/host/${id}`); });
await each(lists["/detections"], ({ id }) => keep(`/detections/${id}`));
await each(lists["/alerts"], async ({ id }) => { await keep(`/alerts/${id}`); await keep(`/alerts/${id}/history`); await keep(`/hunting/connections/alert/${id}`); });
await each(lists["/anomalies"], async ({ id }) => { await keep(`/anomalies/${id}`); await keep(`/anomalies/${id}/comparison`); });

const predictions = new Set([...lists["/explanations"], ...lists["/anomalies"]].map((r) => r.prediction_id).filter(Boolean));
const ofFlows = new Set();
await each(lists["/flows"], async ({ id }) => {
  const flow = await keep(`/flows/${id}`);
  await keep(`/hunting/connections/flow/${id}`);
  // Flows that were not flagged are missing in the list of anomalies, but their page shows the comparison as well.
  if (flow.anomaly) { await keep(`/anomalies/${flow.anomaly.id}`); await keep(`/anomalies/${flow.anomaly.id}/comparison`); pages.anomalies.add(String(flow.anomaly.id)); }
  for (const p of [flow.prediction, ...(flow.predictions ?? [])]) if (p?.id) ofFlows.add(p.id);
});
console.log(`Predictions: ${predictions.size} with a page, ${ofFlows.size} of flows`);
await each(predictions, (id) => keep(`/inference/predictions/${id}`));
await each(new Set([...predictions, ...ofFlows]), (id) => keep(`/inference/predictions/${id}/feedback`));
// This answer runs every comparable model and takes seconds. A sample is enough.
const sample = [...lists["/explanations"].map((e) => e.prediction_id).filter(Boolean), ...[...ofFlows].sort((a, b) => b - a).slice(0, 25), ...[...predictions].sort((a, b) => b - a).slice(0, 25)];
for (const id of new Set(sample)) await keep(`/inference/predictions/${id}/disagreement`);

const ids = (path) => lists[path].map((r) => String(r.id));
Object.assign(pages, {
  alerts: ids("/alerts"), analysis: ids("/inference/runs"), anomalies: [...new Set([...ids("/anomalies"), ...pages.anomalies])], assets: ids("/hosts"), captures, correlation: ids("/alert-groups"), datasets: ids("/datasets"), detections: ids("/detections"),
  experiments: ids("/ml/training-runs"), flows: ids("/flows"), incidents: ids("/incidents"), investigations: ids("/investigations"), models: ids("/ml/models"), monitoring: ids("/monitoring/sessions"),
  predictions: [...predictions].map(String), reanalysis: ids("/historical-analyses"), rules: ids("/rules"), validation: ids("/validation-runs"),
});

// Logs of failed runs can name folders of this computer. The part with the user name is removed.
const text = JSON.stringify({ recorded_at: new Date().toISOString(), pages, files }).replace(/[A-Z]:\\\\Users\\\\[^\\"]+\\\\/gi, "~\\\\");
const local = /[A-Z]:\\\\Users[^"]{0,60}|\/Users\/|\/home\//i.exec(text);
if (local) throw new Error(`The recording contains a path of this computer: ${local[0]}`);
const target = resolve(import.meta.dirname, "recording.json.gz");
writeFileSync(target, gzipSync(text, { level: 9 }));
console.log(`${Object.keys(files).length} files, ${(text.length / 1e6).toFixed(1)} MB, compressed to ${target}`);
