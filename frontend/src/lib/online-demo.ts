/**
 * The public demonstration on GitHub Pages has no server. There, requests are answered from a recording of the real API
 * (frontend/online-demo). Anything that was not recorded is refused with a clear message, never guessed.
 */
export const ONLINE_DEMO = process.env.NEXT_PUBLIC_ONLINE_DEMO === "1";
export const REPOSITORY = "https://github.com/vbvkr/Threat_Platform";

type Row = Record<string, unknown>;
/** Reads one recorded file. Undefined when it does not exist. */
export type Load = (file: string) => Promise<unknown>;
export interface DemoAnswer {
  status: number;
  body: unknown;
}

const API = "/api/v1";
const SEVERITIES = ["info", "low", "medium", "high", "critical"];
const PAGING = ["page", "page_size", "sort", "order"];

/** Lists that are recorded completely, with their standard order and the time that a time range applies to. */
export const LISTS: Record<string, { sort: string; time?: string }> = {
  "/alert-groups": { sort: "last_occurrence" },
  "/alerts": { sort: "occurred_at", time: "occurred_at" },
  "/anomalies": { sort: "created_at" },
  "/captures": { sort: "created_at" },
  "/datasets": { sort: "created_at" },
  "/detections": { sort: "occurred_at", time: "occurred_at" },
  "/detections/runs": { sort: "created_at" },
  "/explanations": { sort: "created_at" },
  "/feature-schemas": { sort: "created_at" },
  "/flows": { sort: "started_at", time: "started_at" },
  "/historical-analyses": { sort: "created_at" },
  "/hosts": { sort: "last_seen" },
  "/hunting/history": { sort: "created_at" },
  "/hunting/saved-searches": { sort: "updated_at" },
  "/incidents": { sort: "updated_at" },
  "/inference/runs": { sort: "created_at" },
  "/investigations": { sort: "updated_at" },
  "/jobs": { sort: "created_at" },
  "/ml/models": { sort: "trained_at" },
  "/ml/training-runs": { sort: "created_at" },
  "/monitoring/sessions": { sort: "created_at" },
  "/preprocessing-configs": { sort: "created_at" },
  "/reports": { sort: "created_at" },
  "/retention/runs": { sort: "created_at" },
  "/rules": { sort: "updated_at" },
  "/rules/tests": { sort: "created_at" },
  "/timeline": { sort: "occurred_at", time: "occurred_at" },
  "/validation-runs": { sort: "created_at" },
};

export const listFile = (path: string) => `lists${path}.json`;

/** The file of one recorded answer. The recorder and the browser use the same rule. */
export function answerFile(path: string, query: URLSearchParams) {
  const parts = [...query].sort(([a], [b]) => a.localeCompare(b)).map(([k, v]) => `${k}=${v}`.replace(/[^\w=.-]/g, "_"));
  return `answers${path}${parts.length ? `~${parts.join(",")}` : ""}.json`;
}

const refuse = (status: number, code: string, message: string): DemoAnswer => ({ status, body: { error: { code, message } } });
const NOT_RECORDED = refuse(404, "not_in_demo", "This view is not part of the online demonstration. Install ThreatPlatform to use it with your own data.");
const READ_ONLY = refuse(403, "read_only_demo", "The online demonstration is read only. Install ThreatPlatform to use this function.");

/** A field of the record, or of the detection, dataset version or file that it contains. */
function field(row: Row, name: string): unknown {
  if (name in row) return row[name];
  for (const inner of [row.detection, row.current, (row.current as Row | undefined)?.file, row.file]) if (inner && typeof inner === "object" && name in inner) return (inner as Row)[name];
  return undefined;
}

const ports = (r: Row) => [field(r, "src_port"), field(r, "dst_port")];
const addresses = (r: Row) => [field(r, "src_ip"), field(r, "dst_ip"), r.ip];

/** Undefined when the filter has no rule here. */
function matches(row: Row, name: string, values: string[]): boolean | undefined {
  const value = values[0];
  switch (name) {
    case "address": return addresses(row).includes(value);
    case "port": return ports(row).map(String).includes(value);
    case "flagged": case "anomalous": return String(row.is_anomaly) === value;
    case "registered": return (row.registered_at != null) === (value === "true");
    case "archived": return (row.archived_at != null) === (value === "true");
    case "minimum_severity": return SEVERITIES.indexOf(String(row.severity)) >= SEVERITIES.indexOf(value);
    case "search": return [row.name, row.title, row.description].some((t) => typeof t === "string" && t.toLowerCase().includes(value.toLowerCase()));
    case "identity": return ((row.observations as Row[] | undefined) ?? []).some((o) => o.value === value.toLowerCase());
  }
  const own = field(row, name);
  return own === undefined ? undefined : values.includes(String(own));
}

function compare(a: unknown, b: unknown, name: string) {
  if (name === "severity") return SEVERITIES.indexOf(String(a)) - SEVERITIES.indexOf(String(b));
  if (typeof a === "number" && typeof b === "number") return a - b;
  // Without the Z, "28" comes before "28.5", as it does for times.
  const [x, y] = [a, b].map((v) => String(v).replace(/(:\d\d(\.\d+)?)Z$/, "$1"));
  return x < y ? -1 : x > y ? 1 : 0;
}

async function list(path: string, query: URLSearchParams, load: Load): Promise<DemoAnswer> {
  let rows = (await load(listFile(path))) as Row[] | undefined;
  if (!rows) return NOT_RECORDED;
  if (path === "/timeline" && (query.has("address") || query.has("capture_id"))) {
    const detections = new Map(((await load(listFile("/detections"))) as Row[]).map((d) => [d.id, d]));
    rows = rows.map((r) => ({ ...r, detection: detections.get(r.detection_id) }));
  }
  if (path === "/alert-groups" && query.has("status")) {
    // The status belongs to the alerts of the group.
    const groups = new Set(((await load(listFile("/alerts"))) as Row[]).filter((a) => a.status === query.get("status")).map((a) => a.group_id));
    rows = rows.filter((r) => groups.has(r.id));
  }
  const { sort: standard, time } = LISTS[path];
  for (const name of new Set(query.keys())) {
    if (PAGING.includes(name) || name === "include_replays" || (path === "/alert-groups" && name === "status")) continue;
    const values = query.getAll(name);
    if (name === "time_from" || name === "time_to") {
      if (!time) return NOT_RECORDED;
      const limit = Date.parse(values[0]);
      rows = rows.filter((r) => (name === "time_from" ? Date.parse(String(r[time])) >= limit : Date.parse(String(r[time])) < limit));
      continue;
    }
    const kept: Row[] = [];
    for (const row of rows) {
      const result = matches(row, name, values);
      if (result === undefined) return NOT_RECORDED;
      if (result) kept.push(row);
    }
    rows = kept;
  }
  const sort = query.get("sort") ?? standard;
  const direction = query.get("order") === "asc" ? 1 : -1;
  if (rows.length && rows.every((r) => field(r, sort) === undefined)) return NOT_RECORDED;
  // The recording has the order of the primary key, which also decides between equal values on the server. Missing values come last.
  const ordered = [...rows].sort((a, b) => {
    const [x, y] = [field(a, sort), field(b, sort)];
    if (x == null || y == null) return x == null ? (y == null ? 0 : 1) : -1;
    const first = compare(x, y, sort) * direction;
    if (first || path !== "/timeline") return first;
    return (compare(a.recorded_at, b.recorded_at, "") || compare(a.category, b.category, "") || compare(a.record_id, b.record_id, "")) * direction;
  });
  const page = Number(query.get("page") ?? 1);
  const size = Number(query.get("page_size") ?? 25);
  return { status: 200, body: { items: ordered.slice((page - 1) * size, page * size), total: ordered.length, page, page_size: size, pages: Math.ceil(ordered.length / size) } };
}

export async function demoAnswer(method: string, address: string, load: Load): Promise<DemoAnswer> {
  if (method !== "GET") return READ_ONLY;
  const url = new URL(address);
  const path = decodeURIComponent(url.pathname).replace(API, "");
  const query = url.searchParams;
  if (path in LISTS) return list(path, query, load);
  if (path.endsWith("/download") || path.endsWith("/archive")) return READ_ONLY;

  const host = /^\/hosts\/(\d+)\/flows$/.exec(path);
  if (host) {
    const record = ((await load(listFile("/hosts"))) as Row[]).find((h) => String(h.id) === host[1]);
    if (!record) return NOT_RECORDED;
    const flows = new URLSearchParams(query);
    flows.set("address", String(record.ip));
    for (const key of ["capture_id", "session_id"]) if (record[key]) flows.set(key, String(record[key]));
    return list("/flows", flows, load);
  }
  if (/^\/inference\/runs\/[^/]+\/rows$/.test(path)) {
    const all = (await load(answerFile(path, new URLSearchParams()))) as Row[] | undefined;
    if (!all) return NOT_RECORDED;
    const rows = query.has("predicted") ? all.filter((r) => r.predicted === query.get("predicted")) : all;
    const offset = Number(query.get("offset") ?? 0);
    const limit = Number(query.get("limit") ?? 50);
    return { status: 200, body: { total: rows.length, offset, limit, rows: rows.slice(offset, offset + limit) } };
  }
  const body = await load(answerFile(path, query));
  return body === undefined ? NOT_RECORDED : { status: 200, body };
}

const files = new Map<string, Promise<unknown>>();

const loadFile: Load = (file) => {
  let answer = files.get(file);
  if (!answer) {
    answer = fetch(`${process.env.NEXT_PUBLIC_BASE_PATH ?? ""}/recorded/${file}`).then((r) => {
      if (r.status === 404) return undefined;
      if (!r.ok) throw new TypeError(`The recording answered with status ${r.status}.`);
      return r.json();
    });
    files.set(file, answer);
    answer.catch(() => files.delete(file));
  }
  return answer;
};

/** Takes the place of fetch in the online demonstration. */
export async function demoFetch(input: Request): Promise<Response> {
  const { status, body } = await demoAnswer(input.method, input.url, loadFile);
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}
