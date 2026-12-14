/** Display rules. A missing value is shown as a dash, never as zero. */

export const MISSING = "–";
type Maybe<T> = T | null | undefined;

const whole = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 0 });
const compactFormat = new Intl.NumberFormat("en-GB", { notation: "compact", maximumFractionDigits: 1 });

export function count(value: Maybe<number>): string {
  return value == null ? MISSING : whole.format(value);
}

export function compact(value: Maybe<number>): string {
  if (value == null) return MISSING;
  return Math.abs(value) < 10_000 ? whole.format(value) : compactFormat.format(value);
}

/** General measurement with a sensible number of digits. */
export function number(value: Maybe<number>, digits = 4): string {
  if (value == null) return MISSING;
  if (!Number.isFinite(value)) return String(value);
  if (value !== 0 && (Math.abs(value) < 1e-4 || Math.abs(value) >= 1e12)) return value.toExponential(2);
  return new Intl.NumberFormat("en-GB", { ...(Math.abs(value) >= 1000 ? { maximumFractionDigits: digits > 4 ? 3 : 0 } : { maximumSignificantDigits: digits }) }).format(value);
}

export function percent(value: Maybe<number>, digits = 1): string {
  if (value == null) return MISSING;
  const p = value * 100;
  if (p > 0 && p < 10 ** -digits) return `<${(10 ** -digits).toFixed(digits)}%`;
  if (p < 100 && Number(p.toFixed(digits)) === 100) return `>${(100 - 10 ** -digits).toFixed(digits)}%`;
  return `${p.toFixed(digits)}%`;
}

export function score(value: Maybe<number>, digits = 4): string {
  return value == null ? MISSING : value.toFixed(digits);
}

export function bytes(value: Maybe<number>): string {
  if (value == null) return MISSING;
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  let v = value;
  while (v >= 1000 && i < units.length - 1) {
    v /= 1000;
    i += 1;
  }
  return `${i === 0 ? v : v.toFixed(v < 10 ? 1 : 0)} ${units[i]}`;
}

export function seconds(value: Maybe<number>): string {
  if (value == null) return MISSING;
  if (value < 0.001) return `${Math.round(value * 1e6)} µs`;
  if (value < 1) return `${Math.round(value * 1000)} ms`;
  if (value < 60) return `${value.toFixed(value < 10 ? 1 : 0)} s`;
  if (value < 3600) return Math.round(value % 60) ? `${Math.floor(value / 60)} min ${Math.round(value % 60)} s` : `${Math.floor(value / 60)} min`;
  return Math.round((value % 3600) / 60) ? `${Math.floor(value / 3600)} h ${Math.round((value % 3600) / 60)} min` : `${Math.floor(value / 3600)} h`;
}

export const micros = (value: Maybe<number>) => seconds(value == null ? null : value / 1e6);

const dateTime = new Intl.DateTimeFormat("en-GB", {
  day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false, timeZone: "UTC",
});
const dateMinute = new Intl.DateTimeFormat("en-GB", {
  day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "UTC",
});

/** Every time on screen is UTC, like the API and the packet captures. */
export function time(value: Maybe<string>): string {
  return value ? dateTime.format(new Date(value)).replace(",", "") : MISSING;
}

export function shortTime(value: Maybe<string | number>): string {
  return value != null && value !== "" ? dateMinute.format(new Date(value)).replace(",", "") : MISSING;
}

export function ago(value: Maybe<string>): string {
  if (!value) return MISSING;
  const s = (Date.now() - new Date(value).getTime()) / 1000;
  if (s < 0) return time(value);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
}

export function between(from: Maybe<string>, to: Maybe<string>): string {
  return from && to ? seconds((new Date(to).getTime() - new Date(from).getTime()) / 1000) : MISSING;
}

const WORDS: Record<string, string> = {
  id: "ID", src: "source", dst: "destination", ip: "IP", pdf: "PDF", csv: "CSV", pcap: "PCAP", tcp: "TCP", udp: "UDP", icmp: "ICMP", arp: "ARP", dns: "DNS", f1: "F1", roc: "ROC", pr: "PR", auc: "AUC",
  ece: "ECE", shap: "SHAP", lime: "LIME", mac: "MAC", ttl: "TTL", iat: "IAT", cic: "CIC", ids: "IDS", svm: "SVM", mlp: "MLP", lightgbm: "LightGBM", xgboost: "XGBoost", catboost: "CatBoost",
};

/** "window_rule_match" -> "Window rule match" */
export function humanise(value: Maybe<string>): string {
  if (!value) return MISSING;
  const text = value.split(/[_\s-]+/).map((w) => WORDS[w.toLowerCase()] ?? w).join(" ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export const shortId = (id: Maybe<string>) => (id ? id.slice(0, 8) : MISSING);

export function endpoint(ip: Maybe<string>, port?: Maybe<number>): string {
  if (!ip) return MISSING;
  return port == null ? ip : ip.includes(":") ? `[${ip}]:${port}` : `${ip}:${port}`;
}

export function entries(record: Maybe<Record<string, number>>): [string, number][] {
  return Object.entries(record ?? {}).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}
