"use client";

import { motion } from "framer-motion";
import { FileUp, Radio, Upload } from "lucide-react";
import Link from "next/link";
import { useMemo } from "react";

import { Chart, ChartPanel } from "@/components/charts/chart";
import { barHeight, bars, timeSeries } from "@/components/charts/options";
import { Table, type Column } from "@/components/data-table";
import { ClassTag, Path, SeverityTag, SourceTag, StatusTag, TextLink, Time } from "@/components/domain";
import { FilterBar, FilterSelect, TimeRange } from "@/components/filters";
import { query } from "@/components/links";
import { Button } from "@/components/ui/button";
import { Badge, Empty, Failure, Notice, Panel, ShareBar, Skeleton } from "@/components/ui/display";
import { useGet, type Schemas } from "@/lib/api";
import { CLASS_ORDER, classColor, optionsOf, SEVERITIES, SEVERITY_COLOR, SOURCES } from "@/lib/domain";
import { ago, bytes, compact, count, entries, humanise, percent, score } from "@/lib/format";
import { useTimeRange, useUrlState } from "@/lib/hooks";
import type { CaseStatistics, DetectionStatistics, Overview, Trends } from "@/lib/shapes";
import { cn } from "@/lib/utils";

type Alert = Schemas["AlertOut"];
const FILTERS = ["range", "from", "to", "origin", "source", "severity", "category"];
export const STEP = { minute: 60_000, hour: 3_600_000, day: 86_400_000, week: 604_800_000 };

/** Trend rows as one line of points per name. */
export function byName<T extends { at: string }>(rows: T[] | undefined, name: (r: T) => string, value: (r: T) => number) {
  const series = new Map<string, [number, number][]>();
  for (const r of rows ?? []) {
    const key = name(r);
    series.set(key, [...(series.get(key) ?? []), [Date.parse(r.at), value(r)]]);
  }
  return series;
}
export const classSeries = (t: Trends | undefined) =>
  [...byName(t?.predictions, (p) => p.class, (p) => p.flows)]
    .sort((a, b) => CLASS_ORDER.indexOf(a[0]) - CLASS_ORDER.indexOf(b[0]))
    .map(([name, points]) => ({ name: name === "Benign" ? "Predicted normal" : name, color: classColor(name), points }));
export const alertSeries = (t: Trends | undefined) => {
  const all = byName(t?.alerts, (a) => a.severity, (a) => a.count);
  return SEVERITIES.filter((s) => all.has(s)).map((s) => ({ name: humanise(s), color: SEVERITY_COLOR[s], points: all.get(s)! }));
};
export const atText = (at: string) => at.replace("T", " ").slice(0, 16);

interface Stage {
  label: string;
  value: number;
  note: string;
  href: string;
  tone: string;
}

/** The path of the data through the platform. Every stage is a count of stored records and opens them. */
function Pipeline({ stages }: { stages: Stage[] }) {
  return (
    <ol className="grid gap-px overflow-hidden rounded-lg border bg-line sm:grid-cols-2 lg:grid-cols-5" aria-label="From observed traffic to cases">
      {stages.map((s, i) => (
        <motion.li key={s.label} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.05, duration: 0.25, ease: "easeOut" }} className="relative bg-card">
          <Link href={s.href} className="block h-full px-5 pb-4 pt-3.5 transition-colors hover:bg-raised focus-visible:outline-offset-[-2px]">
            <span className="absolute inset-x-0 top-0 h-0.5" style={{ background: s.tone }} aria-hidden />
            <span className="text-xs font-medium text-soft">{s.label}</span>
            <span className="mt-1 block text-[1.75rem] font-semibold leading-9 tracking-tight text-ink" title={count(s.value)}>{compact(s.value)}</span>
            <span className="block text-xs text-dim">{s.note}</span>
          </Link>
          {i < stages.length - 1 && (
            <svg viewBox="0 0 10 20" className="pointer-events-none absolute -right-2.5 top-1/2 z-10 hidden h-5 w-2.5 -translate-y-1/2 lg:block" aria-hidden>
              <path d="M0 0 9 10 0 20" fill="var(--color-card)" stroke="var(--color-line-strong)" />
            </svg>
          )}
        </motion.li>
      ))}
    </ol>
  );
}

export function SeverityBreakdown({ counts, href }: { counts: Record<string, number>; href: (severity: string) => string }) {
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  return (
    <div>
      <div className="flex h-2 gap-0.5 overflow-hidden rounded-full" aria-hidden>
        {SEVERITIES.filter((s) => counts[s]).map((s) => <span key={s} style={{ flex: counts[s], background: SEVERITY_COLOR[s] }} />)}
      </div>
      <ul className="mt-3 space-y-0.5">
        {SEVERITIES.filter((s) => s !== "info" || counts[s]).map((s) => (
          <li key={s}>
            <Link href={href(s)} className="-mx-2 flex items-center justify-between rounded-md px-2 py-2 hover:bg-raised">
              <SeverityTag severity={s} />
              <span className="text-sm text-ink num">{count(counts[s] ?? 0)}<span className="ml-2 inline-block w-12 text-right text-xs text-dim">{percent(total ? (counts[s] ?? 0) / total : 0, 0)}</span></span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}

export const ALERT_COLUMNS: Column<Alert>[] = [
  { key: "severity", header: "Severity", cell: (a) => <SeverityTag severity={a.severity} />, className: "w-24", sort: "severity" },
  { key: "title", header: "Alert", cell: (a) => <span className="block truncate text-ink">{a.title}</span> },
  { key: "source", header: "Source", cell: (a) => <SourceTag source={a.detection.source} />, from: "md" },
  { key: "path", header: "Connection", cell: (a) => <Path src={a.detection.src_ip} dst={a.detection.dst_ip} dport={a.detection.dst_port} />, from: "2xl" },
  { key: "status", header: "Status", cell: (a) => <StatusTag status={a.status} /> },
  { key: "time", header: "Traffic time (UTC)", cell: (a) => <Time at={a.occurred_at} className="text-xs" />, from: "lg", sort: "occurred_at" },
];

export function CommandCentre() {
  const url = useUrlState();
  const range = useTimeRange(url);
  const origin = url.get("origin") as "capture" | "live" | undefined;
  const [source, severity, category] = ["source", "severity", "category"].map(url.get);
  const traffic = { time_from: range.time_from, time_to: range.time_to, origin };
  const filters = { ...traffic, source: source as "model" | undefined, severity: severity as "low" | undefined, detection_type: category };
  const live = { refetchInterval: 15_000 };
  const overview = useGet<"/api/v1/analytics/overview", Overview>("/api/v1/analytics/overview", { params: { query: filters } }, live);
  const trends = useGet<"/api/v1/analytics/trends", Trends>("/api/v1/analytics/trends", { params: { query: { ...filters, interval: "auto" } } }, live);
  const statistics = useGet<"/api/v1/analytics/detections", DetectionStatistics>("/api/v1/analytics/detections", { params: { query: traffic } });
  const cases = useGet<"/api/v1/analytics/cases", Record<"investigations" | "incidents", CaseStatistics>>("/api/v1/analytics/cases");
  const investigations = useGet("/api/v1/investigations", { params: { query: { page_size: 3, sort: "updated_at" } } });
  const incidents = useGet("/api/v1/incidents", { params: { query: { page_size: 3, sort: "updated_at" } } });
  const sessions = useGet("/api/v1/monitoring/sessions", { params: { query: { page_size: 4 } } });
  const captures = useGet("/api/v1/captures", { params: { query: { page_size: 1 } } });

  const types = useMemo(() => [...new Set(statistics.data?.frequency.map((f) => f.detection_type))].sort(), [statistics.data]);
  const flowsBySeries = useMemo(() => classSeries(trends.data), [trends.data]);
  const alertsBySeries = useMemo(() => alertSeries(trends.data), [trends.data]);

  if (overview.error && !overview.data) return <Panel><Failure error={overview.error} retry={() => overview.refetch()} /></Panel>;
  const o = overview.data;
  const alertLink = (extra: Record<string, string | undefined> = {}) => query("/alerts", { range: url.get("range"), from: url.get("from"), to: url.get("to"), source, severity, type: category, ...extra });
  const attacks = o ? entries(o.predictions.classes).filter(([name, n]) => name !== "Benign" && n > 0) : [];
  const detected = o ? Object.values(o.detections_by_source).reduce((a, b) => a + b, 0) : 0;
  const nothing = o && o.traffic.flows === 0 && o.datasets.files === 0 && captures.data?.total === 0;
  const step = trends.data && STEP[trends.data.interval];

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-semibold tracking-tight">Command Centre</h1>
        <FilterBar url={url} keys={FILTERS}>
          <TimeRange url={url} />
          <FilterSelect url={url} name="origin" all="All traffic" options={[{ value: "capture", label: "Packet captures" }, { value: "live", label: "Live monitoring" }]} />
          <FilterSelect url={url} name="source" all="All detection sources" options={optionsOf(Object.keys(SOURCES), (s) => SOURCES[s].label)} />
          <FilterSelect url={url} name="severity" all="All severities" options={optionsOf(SEVERITIES, humanise)} />
          <FilterSelect url={url} name="category" all="All categories" options={optionsOf(types, (t) => t)} />
        </FilterBar>
      </div>

      {nothing ? (
        <Panel>
          <Empty icon={<FileUp />} title="No traffic has been analysed yet"
            action={<><Button asChild variant="primary"><Link href="/captures"><Upload />Upload a packet capture</Link></Button><Button asChild><Link href="/datasets">Open datasets</Link></Button><Button asChild><Link href="/monitoring"><Radio />Live monitoring</Link></Button></>}>
            Every number on this page comes from stored records. Analyse a packet capture, or monitor an interface you are authorised to inspect, and the results appear here.
          </Empty>
        </Panel>
      ) : o ? (
        <Pipeline stages={[
          { label: "Observed flows", value: o.traffic.flows, note: `${compact(o.traffic.packets)} packets, ${bytes(o.traffic.wire_bytes)}`, href: "/traffic", tone: "#33444d" },
          { label: "Analysed by the model", value: o.predictions.scored_flows, note: `${count(o.predictions.predicted_normal)} predicted normal`, href: "/flows", tone: "#1f5a6b" },
          { label: "Detections", value: detected, note: `${count(o.predictions.predicted_malicious)} predicted attacks, ${count(o.anomalies.flagged)} anomalies`, href: "/correlation", tone: "#2597b5" },
          { label: "New alerts", value: o.alerts.by_status.new ?? 0, note: `${count(o.alerts.total)} in total, ${count(o.alerts.groups)} groups`, href: alertLink({ status: "new" }), tone: "#38bdd8" },
          { label: "Open cases", value: o.investigations.open + o.incidents.open, note: `${count(o.investigations.open)} investigations, ${count(o.incidents.open)} incidents`, href: "/investigations", tone: "#4c8dff" },
        ]} />
      ) : <Skeleton className="h-27 w-full rounded-lg" />}

      {(source || severity || category) && <Notice>Detection source, severity and category limit detections and alerts. Traffic and model predictions stay complete.</Notice>}

      <div className="grid gap-5 xl:grid-cols-3">
        <ChartPanel className="xl:col-span-2" title="Traffic by predicted class" description={trends.data ? `Flows per ${trends.data.interval}. Predictions, not confirmed attacks` : undefined}
          empty={trends.data && flowsBySeries.length === 0 ? "No scored flows in this time range" : undefined}
          table={{ columns: ["Time (UTC), class", "Flows"], rows: trends.data?.predictions.map((p) => [`${atText(p.at)} ${p.class}`, p.flows]) ?? [] }}>
          {trends.error && !trends.data ? <Failure error={trends.error} retry={() => trends.refetch()} /> : trends.data ? <Chart label="Flows over time by predicted class" height={272} option={timeSeries(flowsBySeries, { zoom: trends.data.traffic.length > 40, step })} /> : <Skeleton className="h-68" />}
        </ChartPanel>
        <Panel title="Alert severity" description="Severity is urgency, not probability" actions={<Button asChild variant="link" className="text-xs"><Link href={alertLink()}>All alerts</Link></Button>}>
          {o ? o.alerts.total ? <SeverityBreakdown counts={o.alerts.by_severity} href={(s) => alertLink({ severity: s })} /> : <Empty title="No alerts in this selection" className="py-8" /> : <Skeleton className="h-52" />}
        </Panel>
      </div>

      <div className="grid gap-5 lg:grid-cols-2 xl:grid-cols-3">
        <ChartPanel title="Attack distribution" description="Flows per predicted attack class" empty={o && !attacks.length ? "No flow was predicted as an attack" : undefined} table={{ columns: ["Class", "Flows"], rows: attacks }}>
          {o ? <Chart label="Flows per predicted attack class" height={Math.max(196, barHeight(attacks.length))} option={bars(attacks.map(([name, value]) => ({ name, value, color: classColor(name) })), { labelWidth: 90 })} /> : <Skeleton className="h-49" />}
        </ChartPanel>
        <ChartPanel title="Alert activity" description={trends.data ? `Alerts per ${trends.data.interval}` : undefined} empty={trends.data && !alertsBySeries.length ? "No alerts in this time range" : undefined}
          table={{ columns: ["Time (UTC), severity", "Alerts"], rows: trends.data?.alerts.map((a) => [`${atText(a.at)} ${a.severity}`, a.count]) ?? [] }}>
          {trends.data ? <Chart label="Alerts over time by severity" height={196} option={timeSeries(alertsBySeries, { step })} /> : <Skeleton className="h-49" />}
        </ChartPanel>
        <Panel title="Detections by source" description="Detectors never share a score" className="lg:col-span-2 xl:col-span-1">
          {o ? detected ? (
            <ul className="space-y-3">
              {entries(o.detections_by_source).map(([name, n]) => (
                <li key={name}>
                  <div className="mb-1.5 flex items-center justify-between"><SourceTag source={name} /><span className="text-sm num">{count(n)}</span></div>
                  <ShareBar share={n / detected} color={SOURCES[name]?.color} />
                </li>
              ))}
            </ul>
          ) : <Empty title="No detections in this selection" className="py-8" /> : <Skeleton className="h-49" />}
        </Panel>
      </div>

      <Panel title="Recent alerts" flush actions={<Button asChild variant="link" className="text-xs"><Link href={alertLink()}>Open the alert queue</Link></Button>}>
        <Table label="Recent alerts" columns={ALERT_COLUMNS} rows={o?.alerts.recent.slice(0, 8)} rowKey={(a) => a.id} href={(a) => `/alerts/${a.id}`} skeleton={5} empty={<Empty title="No alerts in this selection">Detections above the level “info” in captures and live sessions create alerts.</Empty>} />
      </Panel>

      <div className="grid gap-5 lg:grid-cols-2 xl:grid-cols-3">
        <Panel title="Deployed models" description="Measured on held-out dataset rows" actions={<Button asChild variant="link" className="text-xs"><Link href="/performance">Performance</Link></Button>}>
          {o ? o.models.length ? (
            <ul className="-my-2 divide-y divide-line">
              {o.models.map((m) => {
                const e = m.evaluations.test ?? m.evaluations.validation;
                return (
                  <li key={m.slot} className="flex items-center justify-between gap-4 py-2.5">
                    <div className="min-w-0"><TextLink href={`/models/${m.model_version_id}`} className="block truncate text-sm">{`${m.name} v${m.version}`}</TextLink><p className="text-xs text-dim">{humanise(m.slot)}</p></div>
                    <div className="shrink-0 text-right">
                      <p className="text-sm num">{score(e?.macro_f1 ?? e?.roc_auc)}</p>
                      <p className="text-xs text-dim">{e?.macro_f1 != null ? "Macro F1" : "ROC AUC"}, {m.evaluations.test ? "test" : "validation"}</p>
                    </div>
                  </li>
                );
              })}
            </ul>
          ) : <Empty title="No model is deployed" action={<Button asChild><Link href="/models">Open the registry</Link></Button>} className="py-8" /> : <Skeleton className="h-40" />}
        </Panel>

        <Panel title="Cases" description={cases.data ? `${count(cases.data.investigations.total)} investigations, ${count(cases.data.incidents.total)} incidents` : undefined}>
          {([["incidents", incidents], ["investigations", investigations]] as const).map(([kind, list]) => (
            <div key={kind} className="mb-3 last:mb-0">
              <p className="mb-1 text-xs font-medium text-dim">{humanise(kind)}</p>
              {list.data?.items.length === 0 && <p className="text-sm text-dim">None yet. Start one from an alert.</p>}
              <ul className="space-y-0.5">
                {list.data?.items.map((c) => (
                  <li key={c.id}><Link href={`/${kind}/${c.id}`} className="-mx-2 flex items-center gap-2.5 rounded-md px-2 py-1.5 hover:bg-raised">
                    <SeverityTag severity={c.severity} /><span className="min-w-0 flex-1 truncate text-sm">{c.title}</span><StatusTag status={c.status} /></Link></li>
                ))}
              </ul>
            </div>
          ))}
        </Panel>

        <Panel title="Monitoring and validation" className="lg:col-span-2 xl:col-span-1">
          <div className="mb-3 flex items-center justify-between rounded-md border bg-base px-3 py-2">
            <span className="flex items-center gap-2 text-sm"><span className={cn("size-2 rounded-full", o?.monitoring.live ? "animate-sheen bg-good" : "bg-dim/60")} aria-hidden />{o?.monitoring.live ? `Live on ${o.monitoring.interface}` : "No live capture running"}</span>
            <Button asChild variant="link" className="text-xs"><Link href={o?.monitoring.live ? `/monitoring/${o.monitoring.session_id}` : "/monitoring"}>Open</Link></Button>
          </div>
          <ul className="space-y-0.5">
            {sessions.data?.items.map((s) => <li key={s.id}><Link href={`/monitoring/${s.id}`} className="-mx-2 flex items-center justify-between rounded-md px-2 py-1.5 text-sm hover:bg-raised"><span className="flex items-center gap-2"><Badge tone={s.kind === "live" ? "good" : "blue"}>{humanise(s.kind)}</Badge><span className="text-xs text-dim">{ago(s.created_at)}</span></span><StatusTag status={s.status} /></Link></li>)}
          </ul>
          <p className="mb-1 mt-3 text-xs font-medium text-dim">Latest validation results</p>
          {o?.validations.length === 0 && <p className="text-sm text-dim">None yet. <TextLink href="/validation">Open the Validation Lab</TextLink></p>}
          <ul className="space-y-0.5">
            {o?.validations.slice(0, 3).map((v) => <li key={v.id}><Link href={`/validation/${v.id}`} className="-mx-2 flex items-center justify-between gap-3 rounded-md px-2 py-1.5 text-sm hover:bg-raised"><span className="min-w-0 truncate">{v.name}</span><span className="shrink-0 text-xs text-dim num">recall {percent(v.candidates[0]?.attack_detection.recall)}</span></Link></li>)}
          </ul>
        </Panel>
      </div>

      {o && o.datasets.files > 0 && (
        <Panel title="Scored dataset files" description="Uploaded or registered files. They have no addresses and are not part of the traffic numbers above"
          actions={<Button asChild variant="link" className="text-xs"><Link href="/analysis">File analysis</Link></Button>}>
          <div className="flex flex-wrap items-baseline gap-x-8 gap-y-3">
            <p><span className="text-lg font-semibold">{count(o.datasets.rows)}</span> <span className="text-sm text-dim">rows in {count(o.datasets.files)} {o.datasets.files === 1 ? "file" : "files"}</span></p>
            {entries(o.datasets.predicted_classes).filter(([, n]) => n).map(([name, n]) => <span key={name} className="flex items-center gap-2"><ClassTag name={name} /><span className="text-sm text-dim num">{count(n)}</span></span>)}
          </div>
        </Panel>
      )}
      {o && <p className="max-w-4xl text-xs text-dim">{o.counting_rules}</p>}
    </>
  );
}
