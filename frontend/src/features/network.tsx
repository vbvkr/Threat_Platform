"use client";

import { Network as NetworkIcon, Upload } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo, useState } from "react";

import { Chart, ChartPanel } from "@/components/charts/chart";
import { barHeight, bars, byteAxis, timeSeries } from "@/components/charts/options";
import { PagedTable, Table, type Column } from "@/components/data-table";
import { Address, SeverityTag, SourceTag, TextLink, Time } from "@/components/domain";
import { FilterBar, FilterSelect, FilterText, TimeRange } from "@/components/filters";
import { Graph } from "@/components/graph";
import { contextHref, query, wholeAddress } from "@/components/links";
import { useCrumb } from "@/components/shell/shell";
import { Button } from "@/components/ui/button";
import { Badge, Empty, Facts, Failure, Metric, MetricRow, Notice, PageHeader, Panel, Query, ShareBar, Skeleton } from "@/components/ui/display";
import { CheckField, Select } from "@/components/ui/form";
import { CaseButton } from "@/components/workflow";
import { useGet, type Schemas } from "@/lib/api";
import { optionsOf, SERIES, SEVERITY_COLOR } from "@/lib/domain";
import { bytes, compact, count, entries, humanise, percent, time } from "@/lib/format";
import { usePaging, useTimeRange, useUrlState, type UrlState } from "@/lib/hooks";
import type { Counts, DetectionStatistics, Overview, Topology, TopologyEdge, TopologyNode, Trends } from "@/lib/shapes";

import { atText, classSeries, STEP } from "./command-centre";
import { useNames } from "./file-analysis";
import { FLOW_COLUMNS } from "./traffic";

type Host = Schemas["HostOut"];

/** A capture or a session: the API never mixes the traffic of two sources. */
function useSource(url: UrlState) {
  const names = useNames();
  const sessions = useGet("/api/v1/monitoring/sessions", { params: { query: { page_size: 50, sort: "created_at" } } });
  const capture = url.get("capture");
  const session = url.get("session");
  const usable = names.captures.filter((c) => c.status === "ready");
  const options = [
    ...usable.map((c) => ({ value: `capture:${c.id}`, label: c.name, hint: `Capture, ${count(c.flow_count)} flows` })),
    ...(sessions.data?.items ?? []).map((s) => ({ value: `session:${s.id}`, label: s.kind === "live" ? `Live on ${s.interface}` : `Replay of ${names.capture(s.capture_id)?.name ?? "a capture"}`, hint: `${humanise(s.kind)} session, ${time(s.created_at)} UTC` })),
  ];
  const choose = (v: string) => { const [kind, id] = v.split(":"); url.set({ capture: kind === "capture" ? id : null, session: kind === "session" ? id : null, address: null, host: null }); };
  return { value: session ? `session:${session}` : capture ? `capture:${capture}` : "", options, choose, capture, session, first: usable[0]?.id, label: options.find((o) => o.value === (session ? `session:${session}` : `capture:${capture}`))?.label };
}

/* ---------------------------------------------------------------- network traffic */

export function TrafficPage() {
  const url = useUrlState();
  const range = useTimeRange(url);
  const names = useNames();
  const origin = url.get("origin") as "capture" | "live" | undefined;
  const filter = { params: { query: { time_from: range.time_from, time_to: range.time_to, origin, capture_id: url.get("capture") } } };
  const overview = useGet<"/api/v1/analytics/overview", Overview>("/api/v1/analytics/overview", filter);
  const trends = useGet<"/api/v1/analytics/trends", Trends>("/api/v1/analytics/trends", { params: { query: { ...filter.params.query, interval: "auto" } } });
  const statistics = useGet<"/api/v1/analytics/detections", DetectionStatistics>("/api/v1/analytics/detections", filter);
  const hosts = useGet("/api/v1/hosts", { params: { query: { page_size: 10, sort: "wire_bytes", capture_id: url.get("capture") } } });
  const o = overview.data;
  const t = trends.data;
  const step = t && STEP[t.interval];
  const classes = useMemo(() => classSeries(t), [t]);
  const series = (key: "wire_bytes" | "packets" | "flows", name: string) => [{ name, color: SERIES[0], points: t?.traffic.map((p) => [Date.parse(p.at), p[key]] as [number, number]) ?? [] }];
  const quiet = t && t.traffic.length === 0 ? "No traffic in this time range" : undefined;
  if (overview.error && !o) return <Panel><Failure error={overview.error} retry={() => overview.refetch()} /></Panel>;
  return (
    <>
      <PageHeader title="Network Traffic" description="What the stored captures and live sessions observed. Replays are left out, because they repeat traffic that is already counted."
        actions={<FilterBar url={url} keys={["range", "from", "to", "origin", "capture"]}><TimeRange url={url} /><FilterSelect url={url} name="origin" all="Captures and live" options={[{ value: "capture", label: "Packet captures" }, { value: "live", label: "Live monitoring" }]} /><FilterSelect url={url} name="capture" all="All captures" options={names.captures.map((c) => ({ value: c.id, label: c.name }))} /></FilterBar>} />
      {o && o.traffic.flows === 0 ? <Panel><Empty title="No traffic in this selection" action={<Button asChild><Link href="/captures"><Upload />Upload a capture</Link></Button>} /></Panel> : (
        <>
          <MetricRow>
            <Metric label="Flows" value={compact(o?.traffic.flows)} note={o && Object.entries(o.traffic.by_origin).map(([k, v]) => `${count(v.flows)} ${k}`).join(", ")} /><Metric label="Packets" value={compact(o?.traffic.packets)} /><Metric label="Volume" value={bytes(o?.traffic.wire_bytes)} />
            <Metric label="Suspicious flows" value={count(o?.suspicious_flows)} note="Reported by at least one detector" /><Metric label="Unusual flows" value={count(o?.anomalies.flagged)} note="Above the anomaly threshold" /><Metric label="Not scored" value={count(o?.traffic.not_scored)} note="For example, single packets" />
          </MetricRow>
          <ChartPanel title="Volume" description={t && `Bytes on the wire per ${t.interval}`} empty={quiet} table={{ columns: ["Time (UTC)", "Bytes", "Packets", "Flows"], rows: t?.traffic.map((p) => [atText(p.at), bytes(p.wire_bytes), count(p.packets), count(p.flows)]) ?? [] }}>
            {t ? <Chart label="Bytes over time" height={240} option={timeSeries(series("wire_bytes", "Volume"), { format: byteAxis, step, zoom: t.traffic.length > 40 })} /> : <Skeleton className="h-60" />}
          </ChartPanel>
          <div className="grid gap-5 xl:grid-cols-2">
            <ChartPanel title="Flows by predicted class" description={t && `Flows per ${t.interval}`} empty={quiet} table={{ columns: ["Time (UTC), class", "Flows"], rows: t?.predictions.map((p) => [`${atText(p.at)} ${p.class}`, p.flows]) ?? [] }}>{t ? <Chart label="Flows over time by class" height={220} option={timeSeries(classes, { step })} /> : <Skeleton className="h-55" />}</ChartPanel>
            <ChartPanel title="Packets" description={t && `Packets per ${t.interval}`} empty={quiet} table={{ columns: ["Time (UTC)", "Packets"], rows: t?.traffic.map((p) => [atText(p.at), count(p.packets)]) ?? [] }}>{t ? <Chart label="Packets over time" height={220} option={timeSeries(series("packets", "Packets"), { step })} /> : <Skeleton className="h-55" />}</ChartPanel>
          </div>
          <div className="grid items-start gap-5 lg:grid-cols-2 xl:grid-cols-3">
            <ChartPanel title="Busiest hosts" description={`Bytes per address and source${range.label === "All time" ? "" : ", over the whole source"}`} empty={hosts.data?.items.length === 0 ? "No hosts" : undefined} table={{ columns: ["Address", "Bytes"], rows: hosts.data?.items.map((h) => [h.ip, bytes(h.wire_bytes)]) ?? [] }}>
              {hosts.data ? <Chart label="Bytes per host" height={barHeight(hosts.data.items.length)} option={bars(hosts.data.items.map((h) => ({ name: h.ip, value: h.wire_bytes })), { format: byteAxis, labelWidth: 120 })} /> : <Skeleton className="h-55" />}
            </ChartPanel>
            <TopAddresses title="Most alerts by source" items={statistics.data?.top_sources} /><TopAddresses title="Most alerts by destination" items={statistics.data?.top_destinations} />
          </div>
          {o && <p className="max-w-4xl text-xs text-dim">{o.counting_rules}</p>}
        </>
      )}
    </>
  );
}

function TopAddresses({ title, items }: { title: string; items: { address: string; alerts: number }[] | undefined }) {
  const max = Math.max(1, ...(items ?? []).map((i) => i.alerts));
  return <Panel title={title}>{!items ? <Skeleton className="h-40" /> : items.length === 0 ? <Empty title="No alerts" className="py-6" /> : <ul className="space-y-3">{items.map((i) => <li key={i.address}><div className="mb-1.5 flex justify-between text-sm"><Address ip={i.address} /><TextLink href={query("/alerts", { address: i.address })}>{count(i.alerts)}</TextLink></div><ShareBar share={i.alerts / max} color={SERIES[0]} /></li>)}</ul>}</Panel>;
}

/* ---------------------------------------------------------------- hosts */

const observed = (h: Host, kind: string) => [...new Set(h.observations.filter((o) => o.kind === kind).map((o) => o.value))];

export function HostList() {
  const url = useUrlState();
  const source = useSource(url);
  const paging = usePaging(url, { sort: "last_seen" });
  const address = wholeAddress(url.get("address"));
  const identity = url.get("identity");
  const list = useGet("/api/v1/hosts", { params: { query: { ...paging, capture_id: source.capture, session_id: source.session, address: address.value, identity } } });
  const columns: Column<Host>[] = [
    { key: "ip", header: "Address", sort: "ip", cell: (h) => <span className="font-mono text-xs font-medium text-ink">{h.ip}</span> },
    { key: "name", header: "Observed names", cell: (h) => <span className="block truncate">{observed(h, "hostname").join(", ") || <span className="text-dim">None seen</span>}</span> },
    { key: "mac", header: "MAC address", cell: (h) => { const m = observed(h, "mac"); return m.length ? <span className="font-mono text-xs">{m[0]}{m.length > 1 && ` and ${m.length - 1} more`}</span> : <span className="text-dim">None seen</span>; }, from: "lg" },
    { key: "protocols", header: "Protocols", cell: (h) => entries(h.protocols).map(([k]) => k).join(", "), from: "md" },
    { key: "src", header: "Flows started", align: "right", sort: "flows_as_source", cell: (h) => count(h.flows_as_source) }, { key: "dst", header: "Received", align: "right", sort: "flows_as_destination", cell: (h) => count(h.flows_as_destination), from: "md" },
    { key: "bytes", header: "Volume", align: "right", sort: "wire_bytes", cell: (h) => bytes(h.wire_bytes) },
    { key: "context", header: "Seen in", cell: (h) => source.options.find((o) => o.value === (h.session_id ? `session:${h.session_id}` : `capture:${h.capture_id}`))?.label ?? "…", from: "xl" },
    { key: "last", header: "Last seen (UTC)", sort: "last_seen", cell: (h) => <Time at={h.last_seen} className="text-xs" />, from: "lg" },
  ];
  return (
    <>
      <PageHeader title="Asset Inventory" description="Addresses that were observed in traffic, once per capture or session. Names and MAC addresses come from packets. Operating systems and services are not guessed." />
      <Panel title="Hosts" flush actions={<FilterBar url={url} keys={["address", "identity", "capture", "session"]}>
        <FilterText url={url} name="address" placeholder="IP address" className="w-40" /><FilterText url={url} name="identity" placeholder="Exact name or MAC" className="w-48" />
        <Select aria-label="Traffic source" className="w-56" value={source.value} clearable="All captures and sessions" onChange={(v) => (v ? source.choose(v) : url.set({ capture: null, session: null }))} options={source.options} /></FilterBar>}>
        {address.incomplete && <p className="border-b px-4 py-2 text-xs text-dim">Type the whole address, for example 10.0.0.5. The list is not filtered by address yet.</p>}
        <PagedTable label="Hosts" query={list} url={url} paging={paging} columns={columns} rowKey={(h) => h.id} href={(h) => `/assets/${h.id}`} noun="hosts" empty={url.active(["address", "identity", "capture", "session"]) ? <Empty title="No host matches these filters" /> : <Empty title="No host has been observed">Hosts appear after a capture has been analysed or a session has run. Dataset files have no addresses.</Empty>} />
      </Panel>
    </>
  );
}

interface Related { detections_by_source: Counts; alerts_by_status: Counts; addresses_sharing_mac: Counts; mac_note: string | null; answered_ports: { port: number; protocol: string; flows: number }[]; answered_ports_note: string; same_address_in_other_contexts: { host_id: number; capture_id: string | null; session_id: string | null; last_seen: string }[]; case_ids: string[]; alert_groups: number }

export function HostDetail() {
  const { id } = useParams<{ id: string }>();
  const url = useUrlState();
  const paging = usePaging(url, { sort: "started_at" });
  const path = { host_id: Number(id) };
  const q = useGet("/api/v1/hosts/{host_id}", { params: { path } });
  const flows = useGet("/api/v1/hosts/{host_id}/flows", { params: { path, query: paging } });
  useCrumb(q.data?.ip);
  return (
    <Query query={q} rows={8}>{(h) => {
      const r = h.related as unknown as Related;
      const alerts = Object.values(r.alerts_by_status).reduce((a, b) => a + b, 0);
      const all = h.flows_as_source + h.flows_as_destination;
      const names = observed(h, "hostname");
      const packets = Object.values(h.protocols).reduce((a, b) => a + b, 0);
      return (
        <>
          <PageHeader title={<span className="font-mono">{h.ip}</span>} meta={<><span>{names.join(", ") || "No name was seen"}</span><span>First seen {time(h.first_seen)} UTC</span><span>Last seen {time(h.last_seen)} UTC</span><TextLink href={contextHref(h) ?? "/captures"}>{h.session_id ? "Session" : "Capture"}</TextLink></>}
            actions={<><Button asChild><Link href={query("/topology", { capture: h.session_id ? null : h.capture_id, session: h.session_id, address: h.ip })}><NetworkIcon />Topology</Link></Button><Button asChild><Link href={query("/timeline", { address: h.ip })}>Timeline</Link></Button><Button asChild><Link href={query("/hunting", { kind: "host", id: h.id })}>Explore connections</Link></Button><CaseButton variant="primary" targets={[{ kind: "host", id: h.id }]} suggestedTitle={`Activity of ${h.ip}`} /></>} />
          <MetricRow>
            <Metric label="Flows started" value={count(h.flows_as_source)} /><Metric label="Flows received" value={count(h.flows_as_destination)} /><Metric label="Volume" value={bytes(h.wire_bytes)} />
            <Metric label="Alerts" value={count(alerts)} note={entries(r.alerts_by_status).map(([k, n]) => `${count(n)} ${humanise(k).toLowerCase()}`).join(", ")} href={query("/alerts", { address: h.ip })} /><Metric label="Alert groups" value={count(r.alert_groups)} href={query("/correlation", { address: h.ip })} /><Metric label="Cases" value={count(r.case_ids.length)} />
          </MetricRow>
          <div className="grid items-start gap-5 lg:grid-cols-2 xl:grid-cols-3">
            <Panel title="Identity observations" description="Where each name or address was read" flush>
              <Table label="Identity observations" rows={h.observations} rowKey={(o) => `${o.kind}${o.value}${o.source}`} empty={<Empty title="No name or MAC address was seen" className="py-6" />} columns={[{ key: "v", header: "Value", cell: (o) => <span className="break-all font-mono text-xs text-ink">{o.value}</span> }, { key: "k", header: "Kind", cell: (o) => humanise(o.kind) }, { key: "s", header: "Seen in", cell: (o) => <Badge>{humanise(o.source)}</Badge> }, { key: "n", header: "Times", align: "right", cell: (o) => count(o.count) }]} />
              {Object.entries(r.addresses_sharing_mac).some(([, n]) => n > 1) && <p className="border-t px-4 py-2.5 text-xs text-dim">{Object.entries(r.addresses_sharing_mac).filter(([, n]) => n > 1).map(([mac, n]) => `${mac} was seen with ${count(n)} addresses.`).join(" ")} {r.mac_note}</p>}
            </Panel>
            <Panel title="Activity">
              <ul className="space-y-3">{entries(h.protocols).map(([p, n]) => <li key={p}><div className="mb-1.5 flex justify-between text-sm"><span>{p}</span><span className="num">{count(n)}<span className="ml-2 text-xs text-dim">{percent(n / Math.max(packets, 1), 0)}</span></span></div><ShareBar share={n / Math.max(packets, 1)} color={SERIES[0]} /></li>)}</ul>
              <p className="mt-4 text-xs font-medium text-dim">Ports that answered</p>
              <p className="mt-1 font-mono text-xs">{r.answered_ports.length ? r.answered_ports.map((p) => `${p.port}/${p.protocol}`).join(", ") : "None"}</p><p className="mt-1 text-xs text-dim">{r.answered_ports_note}</p>
            </Panel>
            <Panel title="Detections" description="Of flows that involve this address" className="lg:col-span-2 xl:col-span-1">{entries(r.detections_by_source).length ? <ul className="space-y-2">{entries(r.detections_by_source).map(([s, n]) => <li key={s} className="flex justify-between"><SourceTag source={s} /><span className="text-sm num">{count(n)}</span></li>)}</ul> : <Empty title="No detector reported this host" className="py-6" />}</Panel>
          </div>
          <Panel title="Flows of this host" description={`${count(all)} in this capture or session`} flush><PagedTable label="Flows of this host" query={flows} url={url} paging={paging} columns={FLOW_COLUMNS.map((c) => (c.sort === "duration_us" ? { ...c, sort: undefined } : c))} rowKey={(f) => f.id} href={(f) => `/flows/${f.id}`} noun="flows" /></Panel>
          {r.same_address_in_other_contexts.length > 0 && <Panel title="The same address elsewhere" description="Another capture can show a different computer with the same address" flush><Table label="The same address in other sources" rows={r.same_address_in_other_contexts} rowKey={(x) => x.host_id} href={(x) => `/assets/${x.host_id}`} columns={[{ key: "k", header: "Source", cell: (x) => (x.session_id ? "Monitoring session" : "Capture") }, { key: "l", header: "Last seen (UTC)", cell: (x) => <Time at={x.last_seen} className="text-xs" /> }]} /></Panel>}
        </>
      );
    }}</Query>
  );
}

/* ---------------------------------------------------------------- topology */

const nodeColor = (severity: string | null) => (severity ? SEVERITY_COLOR[severity] : "#51636e");

function NodePanel({ node, edges, scope, url }: { node: TopologyNode; edges: TopologyEdge[]; scope: { capture?: string; session?: string }; url: UrlState }) {
  const peers = edges.filter((e) => e.source === node.id || e.target === node.id).sort((a, b) => b.wire_bytes - a.wire_bytes);
  return (
    <Panel title={<span className="font-mono">{node.label}</span>} description={node.hostnames.join(", ") || "No name was seen"}>
      <Facts items={[{ label: "Flows in this view", value: count(node.flows) }, { label: "Volume in this view", value: bytes(node.wire_bytes) }, { label: "Detections", value: count(node.detections) }, { label: "Highest severity", value: node.highest_severity ? <SeverityTag severity={node.highest_severity} /> : "None" }, ...[...new Set(node.mac_addresses)].map((m) => ({ label: "MAC address", value: m, mono: true }))]} />
      <div className="mt-3 flex flex-wrap gap-2">{node.host_id && <Button asChild size="sm" variant="primary"><Link href={`/assets/${node.host_id}`}>Open the host</Link></Button>}<Button size="sm" onClick={() => url.set({ address: node.id })}>Centre on it</Button><Button asChild size="sm"><Link href={query("/alerts", { address: node.id })}>Alerts</Link></Button>{node.host_id && <CaseButton size="sm" targets={[{ kind: "host", id: node.host_id }]} suggestedTitle={`Activity of ${node.id}`} />}</div>
      <p className="mb-1 mt-4 text-xs font-medium text-dim">Connections</p>
      <ul className="max-h-64 space-y-0.5 overflow-y-auto">{peers.map((e) => <li key={e.id}><Link href={scope.session ? query(`/monitoring/${scope.session}`, { tab: "flows", address: e.source === node.id ? e.target : e.source }) : query("/flows", { capture: scope.capture, address: e.source === node.id ? e.target : e.source })} className="-mx-2 flex items-center justify-between gap-3 rounded-md px-2 py-1.5 hover:bg-raised"><span className="flex min-w-0 items-center gap-2 font-mono text-xs"><span className="text-dim">{e.source === node.id ? "→" : "←"}</span><span className="truncate">{e.source === node.id ? e.target : e.source}</span></span><span className="shrink-0 text-xs text-dim num">{count(e.flows)} flows</span></Link></li>)}</ul>
    </Panel>
  );
}

function EdgePanel({ edge }: { edge: TopologyEdge }) {
  return (
    <Panel title={<span className="font-mono text-xs">{edge.source} → {edge.target}</span>} description="The arrow points from the sender of the first packet">
      <Facts items={[{ label: "Flows", value: count(edge.flows) }, { label: "Suspicious flows", value: count(edge.suspicious_flows) }, { label: "Packets", value: count(edge.packets) }, { label: "Volume", value: bytes(edge.wire_bytes) }, { label: "Protocols", value: edge.protocols.join(", ") }, { label: "Highest severity", value: edge.highest_severity ? <SeverityTag severity={edge.highest_severity} /> : "None" }, { label: "First seen", value: <Time at={edge.first_seen} /> }, { label: "Last seen", value: <Time at={edge.last_seen} /> }]} />
      <p className="mb-1.5 mt-4 text-xs font-medium text-dim">Example flows</p><div className="flex flex-wrap gap-2">{edge.sample_flow_ids.map((f) => <Button key={f} asChild size="sm"><Link href={`/flows/${f}`}>Flow {f}</Link></Button>)}</div>
      <div className="mt-3"><CaseButton size="sm" targets={edge.sample_flow_ids.map((f) => ({ kind: "flow", id: f }))} label="Investigate the examples" suggestedTitle={`Traffic from ${edge.source} to ${edge.target}`} suggestedSeverity={edge.highest_severity ?? "low"} /></div>
    </Panel>
  );
}

export function TopologyPage() {
  const url = useUrlState();
  const source = useSource(url);
  const range = useTimeRange(url);
  const address = wholeAddress(url.get("address"));
  const [pick, setPick] = useState<{ kind: "node" | "edge"; id: string } | null>(null);
  const capture = source.session ? undefined : (source.capture ?? source.first);
  const max = url.int("max", 100);
  const depth = url.int("depth", 1);
  const q = useGet<"/api/v1/topology", Topology>("/api/v1/topology", { params: { query: { capture_id: capture, session_id: source.session, address: address.value, depth: address.value ? depth : undefined, protocol: url.get("protocol"), suspicious_only: url.flag("suspicious") || undefined, time_from: range.time_from, time_to: range.time_to, max_edges: max } } }, { enabled: Boolean(capture || source.session) });
  const nodes = useMemo(() => q.data?.elements.nodes.map((n) => n.data) ?? [], [q.data]);
  const edges = useMemo(() => q.data?.elements.edges.map((e) => e.data) ?? [], [q.data]);
  const largest = Math.max(1, ...nodes.map((n) => n.wire_bytes));
  const widest = Math.max(1, ...edges.map((e) => e.wire_bytes));
  const views = useMemo(() => ({
    nodes: nodes.map((n) => ({ id: n.id, label: n.hostnames[0] ? `${n.hostnames[0].split(".")[0]}\n${n.label}` : n.label, color: nodeColor(n.highest_severity), size: 18 + 26 * Math.sqrt(n.wire_bytes / largest), ring: n.id === address.value ? "#e8edf0" : "#080d10" })),
    edges: edges.map((e) => ({ id: e.id, source: e.source, target: e.target, color: e.highest_severity ? SEVERITY_COLOR[e.highest_severity] : "#33444d", width: 1 + 5 * Math.sqrt(e.wire_bytes / widest) })),
  }), [nodes, edges, largest, widest, address.value]);
  const node = pick?.kind === "node" ? nodes.find((n) => n.id === pick.id) : undefined;
  const edge = pick?.kind === "edge" ? edges.find((e) => e.id === pick.id) : undefined;
  const scope = { capture, session: source.session };
  const none = !capture && !source.session;
  return (
    <>
      <PageHeader title="Network Topology" description="Who talked to whom in one capture or session. Only observed addresses are drawn."
        actions={<Select aria-label="Traffic source" className="w-72" value={source.value || (capture ? `capture:${capture}` : "")} onChange={(v) => { setPick(null); source.choose(v); }} options={source.options} placeholder="Choose a capture or session" />} />
      {none ? <Panel><Empty icon={<NetworkIcon />} title="No traffic to draw" action={<Button asChild><Link href="/captures"><Upload />Upload a capture</Link></Button>}>A topology needs addresses, so it is drawn from packet captures and monitoring sessions. Dataset files have none.</Empty></Panel> : (
        <>
          <FilterBar url={url} keys={["address", "protocol", "suspicious", "range", "from", "to", "max", "depth"]}>
            <FilterText url={url} name="address" placeholder="Centre on an address" className="w-48" />
            {address.value && <FilterSelect url={url} name="depth" all="1 step away" options={[{ value: "2", label: "2 steps away" }, { value: "3", label: "3 steps away" }]} />}
            <FilterSelect url={url} name="protocol" all="All protocols" options={optionsOf(["TCP", "UDP", "ICMP"], (p) => p)} /><TimeRange url={url} />
            <FilterSelect url={url} name="max" all="Up to 100 connections" options={[{ value: "250", label: "Up to 250" }, { value: "500", label: "Up to 500" }]} />
            <CheckField label="Suspicious only" checked={url.flag("suspicious")} onCheckedChange={(v) => url.set({ suspicious: v === true })} />
          </FilterBar>
          {q.data?.truncated && <Notice>The {count(q.data.shown_edges)} connections that matter most of {count(q.data.total_edges)} are shown. Filter by address, protocol or time to see the others.</Notice>}
          <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-[minmax(0,1fr)_21rem]">
            <Panel title={source.label ?? "Connections"} description={q.data ? `${count(nodes.length)} addresses, ${count(edges.length)} connections` : undefined} flush>
              {q.error && !q.data ? <Failure error={q.error} retry={() => q.refetch()} /> : q.data && nodes.length === 0 ? <Empty title="No connection matches these filters" className="h-[34rem]" /> : <Graph label="Connections between hosts. The table below lists the same connections." className="h-[34rem] rounded-b-lg" nodes={views.nodes} edges={views.edges} selected={pick?.id} onSelect={setPick} />}
            </Panel>
            <div className="space-y-5">
              {node ? <NodePanel node={node} edges={edges} scope={scope} url={url} /> : edge ? <EdgePanel edge={edge} /> : (
                <Panel title="Reading the graph"><ul className="space-y-2 text-sm text-soft"><li>Choose a host or a connection to see its details.</li><li>Larger hosts and thicker lines carried more bytes.</li><li>Colour shows the highest severity of a detection.</li></ul>
                  <ul className="mt-3 space-y-1.5">{["high", "medium", "low"].map((s) => <li key={s}><SeverityTag severity={s} /></li>)}<li className="flex items-center gap-2 text-xs text-dim"><span className="size-3 rounded-full" style={{ background: nodeColor(null) }} />No detection</li></ul></Panel>
              )}
            </div>
          </div>
          <Panel title="Connections" description="The same data as a table" flush><div tabIndex={0} className="max-h-96 overflow-y-auto"><Table label="Connections" rows={q.data ? edges : undefined} rowKey={(e) => e.id} onRow={(e) => setPick({ kind: "edge", id: e.id })} isSelected={(e) => e.id === pick?.id} empty={<Empty title="No connection" className="py-6" />} columns={[
            { key: "s", header: "From", cell: (e) => <span className="font-mono text-xs text-ink">{e.source}</span> }, { key: "t", header: "To", cell: (e) => <span className="font-mono text-xs text-ink">{e.target}</span> }, { key: "p", header: "Protocols", cell: (e) => e.protocols.join(", ") }, { key: "f", header: "Flows", align: "right", cell: (e) => count(e.flows) }, { key: "x", header: "Suspicious", align: "right", cell: (e) => count(e.suspicious_flows), from: "md" }, { key: "b", header: "Volume", align: "right", cell: (e) => bytes(e.wire_bytes), from: "md" }, { key: "sev", header: "Severity", cell: (e) => (e.highest_severity ? <SeverityTag severity={e.highest_severity} /> : "–") },
          ]} /></div></Panel>
          {q.data && <p className="text-xs text-dim">{q.data.note}</p>}
        </>
      )}
    </>
  );
}
