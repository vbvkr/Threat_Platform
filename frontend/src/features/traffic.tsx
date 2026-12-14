"use client";

import { FileSearch, Network, RefreshCw, Rewind, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { Chart, ChartPanel } from "@/components/charts/chart";
import { barHeight, bars, byteAxis, histogram, timeSeries } from "@/components/charts/options";
import { PagedTable, Table, type Column } from "@/components/data-table";
import { Address, ClassTag, Path, StatusTag, TextLink, Time } from "@/components/domain";
import { FilterBar, FilterSelect, FilterText, TimeRange } from "@/components/filters";
import { contextHref, query, wholeAddress } from "@/components/links";
import { useCrumb } from "@/components/shell/shell";
import { Button } from "@/components/ui/button";
import { Badge, CopyText, Empty, Facts, Metric, MetricRow, Notice, PageHeader, Panel, Query, ShareBar, Tabs } from "@/components/ui/display";
import { Select } from "@/components/ui/form";
import { Confirm } from "@/components/ui/overlay";
import { CaseButton, JobStatus, ReportButton, UploadZone } from "@/components/workflow";
import { api, unwrap, useAction, useGet, type Schemas } from "@/lib/api";
import { CLASS_ORDER, classColor, optionsOf, SERIES } from "@/lib/domain";
import { between, bytes, compact, count, endpoint, entries, humanise, micros, number, percent, seconds, time } from "@/lib/format";
import { isActive, usePaging, useTimeRange, useUrlState, type UrlState } from "@/lib/hooks";
import type { TrafficDetails } from "@/lib/shapes";

import { DetectionTable } from "./detections";
import { AnomalyCompare } from "./explanations";
import { useNames } from "./file-analysis";
import { ExplainPrediction, FeatureValues, Feedback, Probabilities, Disagreement } from "./prediction";

export type Flow = Schemas["FlowListItem"];

/* ---------------------------------------------------------------- flow lists */

export function FlowResult({ flow }: { flow: Pick<Flow, "predicted" | "confidence" | "is_anomaly" | "not_scored_reason"> }) {
  return (
    <span className="flex items-center gap-2">
      {flow.predicted ? <ClassTag name={flow.predicted} confidence={flow.confidence} /> : <span className="text-xs text-dim">{flow.not_scored_reason ? `Not scored: ${humanise(flow.not_scored_reason).toLowerCase()}` : "Not scored"}</span>}
      {flow.is_anomaly && <Badge tone="warn" title="The anomaly score is above the threshold">Unusual</Badge>}
    </span>
  );
}

export const FLOW_COLUMNS: Column<Flow>[] = [
  { key: "path", header: "Connection", cell: (f) => <Path src={f.src_ip} sport={f.src_port} dst={f.dst_ip} dport={f.dst_port} /> },
  { key: "protocol", header: "Protocol", cell: (f) => f.protocol, className: "w-20" },
  { key: "result", header: "Predicted class", cell: (f) => <FlowResult flow={f} /> },
  { key: "packets", header: "Packets out / in", align: "right", cell: (f) => `${count(f.fwd_packets)} / ${count(f.bwd_packets)}`, from: "lg" },
  { key: "bytes", header: "Size", align: "right", sort: "wire_bytes", cell: (f) => bytes(f.wire_bytes), from: "md" },
  { key: "duration", header: "Duration", align: "right", sort: "duration_us", cell: (f) => micros(f.duration_us), from: "xl" },
  { key: "time", header: "Started (UTC)", sort: "started_at", cell: (f) => <Time at={f.started_at} className="text-xs" />, from: "lg" },
];

const FLOW_KEYS = ["address", "port", "protocol", "predicted", "unusual", "range", "from", "to"];

/** The flows of one capture, one session, or of all captures, with the filters of the API. */
export function FlowTable({ url, captureId, sessionId, title = "Flows" }: { url: UrlState; captureId?: string; sessionId?: string; title?: string }) {
  const paging = usePaging(url, { sort: "started_at" });
  const range = useTimeRange(url);
  const [chosen, setChosen] = useState(new Set<string>());
  const address = wholeAddress(url.get("address"));
  const port = Number(url.get("port"));
  const list = useGet("/api/v1/flows", {
    params: { query: { ...paging, capture_id: captureId ?? url.get("capture"), session_id: sessionId, address: address.value, port: Number.isInteger(port) && port > 0 && port < 65536 ? port : undefined, protocol: url.get("protocol"), predicted: url.get("predicted"), anomalous: url.flag("unusual") || undefined, time_from: range.time_from, time_to: range.time_to } },
  });
  return (
    <Panel title={title} flush actions={<FilterBar url={url} keys={FLOW_KEYS}>
      <FilterText url={url} name="address" placeholder="IP address" className="w-40" />
      <FilterText url={url} name="port" placeholder="Port" className="w-24" />
      <FilterSelect url={url} name="protocol" all="All protocols" options={optionsOf(["TCP", "UDP", "ICMP"], (p) => p)} className="min-w-32" />
      <FilterSelect url={url} name="predicted" all="All predictions" options={optionsOf(CLASS_ORDER, (c) => (c === "Benign" ? "Benign (normal)" : c))} />
      <FilterSelect url={url} name="unusual" all="Usual and unusual" options={[{ value: "true", label: "Unusual only" }]} />
      <TimeRange url={url} />
    </FilterBar>}>
      {address.incomplete && <p className="border-b px-4 py-2 text-xs text-dim">Type the whole address, for example 10.0.0.5. The list is not filtered by address yet.</p>}
      {chosen.size > 0 && (
        <div className="flex flex-wrap items-center gap-3 border-b bg-accent/[0.05] px-4 py-2 text-sm">
          <span>{count(chosen.size)} selected</span>
          <CaseButton size="sm" targets={[...chosen].map((id) => ({ kind: "flow", id: Number(id) }))} suggestedTitle="Suspicious flows" onDone={() => setChosen(new Set())} />
          <Button size="sm" variant="ghost" onClick={() => setChosen(new Set())}>Clear selection</Button>
        </div>
      )}
      <PagedTable label={title} query={list} url={url} paging={paging} columns={FLOW_COLUMNS} rowKey={(f) => f.id} href={(f) => `/flows/${f.id}`} noun="flows" selection={{ ids: chosen, change: setChosen }}
        empty={url.active(FLOW_KEYS) ? <Empty title="No flow matches these filters" /> : <Empty title="No flows yet">Flows come from analysed packet captures and monitoring sessions.</Empty>} />
    </Panel>
  );
}

export function FlowList() {
  const url = useUrlState();
  const names = useNames();
  return (
    <>
      <PageHeader title="Flow Inspector" description="Every flow of the stored captures. A flow is one conversation between two endpoints; open it for its verdict, its features and the reasons behind both."
        actions={<Select aria-label="Capture" className="w-64" value={url.get("capture")} clearable="All captures" onChange={(v) => url.set({ capture: v })} options={names.captures.map((c) => ({ value: c.id, label: c.name }))} />} />
      <FlowTable url={url} />
    </>
  );
}

/* ---------------------------------------------------------------- traffic summary, shared by captures and sessions */

export const details = (d: unknown) => (d ?? {}) as TrafficDetails;
const attacksIn = (d: TrafficDetails) => Object.entries(d.predictions?.predicted_classes ?? {}).reduce((a, [c, n]) => (c === "Benign" ? a : a + n), 0);

export function TrafficMetrics({ d, flows }: { d: TrafficDetails; flows?: number | null }) {
  const p = d.predictions;
  const detected = entries(d.detections?.detections);
  return (
    <MetricRow>
      <Metric label="Packets" value={compact(d.packets)} note={d.packets_per_second != null ? `${number(d.packets_per_second, 3)} per second` : undefined} title={count(d.packets)} />
      <Metric label="Volume" value={bytes(d.wire_bytes)} note={d.bits_per_second != null ? `${bytes(d.bits_per_second / 8)} per second` : undefined} />
      <Metric label="Flows" value={count(d.flows?.stored ?? flows)} note={d.flows ? `${count(d.flows.scored)} scored` : undefined} />
      <Metric label="Predicted attacks" value={count(p ? attacksIn(d) : null)} note="Flows, not confirmed" tone={p && attacksIn(d) ? "var(--color-high)" : undefined} />
      <Metric label="Unusual flows" value={count(p?.anomalies?.flagged)} note={p?.anomalies ? `of ${count(p.anomalies.scored)} compared` : "No detector was active"} />
      <Metric label="Detections" value={count(d.detections ? detected.reduce((a, [, n]) => a + n, 0) : null)} note={d.detections ? `${count(d.detections.new_alerts)} new alerts` : undefined} />
    </MetricRow>
  );
}

export function TrafficSummary({ d, scope }: { d: TrafficDetails; scope: { capture?: string; session?: string } }) {
  const t = d.timeline;
  const start = t ? Date.parse(t.starts_at) : 0;
  const points = t?.packets.map((n, i) => [start + i * t.seconds_per_point * 1000, n] as [number, number]) ?? [];
  const classes = entries(d.predictions?.predicted_classes).filter(([, n]) => n);
  const protocols = entries(d.transport_protocols);
  const top = entries(d.top_addresses_by_bytes).slice(0, 10);
  const confidence = d.predictions?.confidence_histogram;
  const all = protocols.reduce((a, [, n]) => a + n, 0);
  const models = [d.models?.classifier, d.models?.anomaly_detector].filter((m) => m != null);
  const warnings = [d.file_truncated && "The file ends in the middle of a packet. Everything before that point was read.", d.packet_limit_reached && "The packet limit was reached, so the rest of the traffic was not read.", d.flows?.flow_limit_reached && "The limit of stored flows was reached.", d.reader_error && `The file could not be read to its end: ${d.reader_error}`, d.detections?.error && `Detection failed: ${d.detections.error}`].filter(Boolean);
  return (
    <div className="space-y-5">
      {warnings.length > 0 && <Notice kind="warn" title="The analysis is incomplete"><ul className="space-y-0.5">{warnings.map((w) => <li key={String(w)}>{w}</li>)}</ul></Notice>}
      <div className="grid gap-5 xl:grid-cols-3">
        <ChartPanel className="xl:col-span-2" title="Packets over time" description={t ? `Packets per ${seconds(t.seconds_per_point)}, time of the capture in UTC` : undefined} empty={points.length ? undefined : "No packets have been counted"} table={{ columns: ["Time (UTC)", "Packets"], rows: points.map(([at, n]) => [time(new Date(at).toISOString()), n]) }}>
          <Chart label="Packets over time" height={220} option={timeSeries([{ name: "Packets", color: SERIES[0], points }])} />
        </ChartPanel>
        <ChartPanel title="Predicted classes" description="Flows per class" empty={classes.length ? undefined : "No flow was scored"} table={{ columns: ["Class", "Flows"], rows: classes }}>
          <Chart label="Flows per predicted class" height={Math.max(220, barHeight(classes.length))} option={bars(classes.map(([name, value]) => ({ name, value, color: classColor(name) })), { labelWidth: 90 })} />
        </ChartPanel>
      </div>
      <div className="grid gap-5 lg:grid-cols-2 xl:grid-cols-3">
        <Panel title="Protocols" description="Packets per transport protocol">
          {protocols.length ? <ul className="space-y-3">{protocols.map(([name, n], i) => <li key={name}><div className="mb-1.5 flex justify-between text-sm"><span>{name}</span><span className="num">{count(n)}<span className="ml-2 text-xs text-dim">{percent(n / all, 1)}</span></span></div><ShareBar share={n / all} color={SERIES[i % SERIES.length]} /></li>)}</ul> : <Empty title="No protocol was recognised" className="py-6" />}
          {d.network_protocols && <p className="mt-4 text-xs text-dim">Network layer: {entries(d.network_protocols).map(([k, n]) => `${k} ${count(n)}`).join(", ")}</p>}
        </Panel>
        <ChartPanel title="Busiest addresses" description="Bytes sent and received" empty={top.length ? undefined : "No addresses were seen"} table={{ columns: ["Address", "Bytes"], rows: top }}>
          <Chart label="Bytes per address" height={barHeight(top.length)} option={bars(top.map(([name, value]) => ({ name, value })), { format: byteAxis, labelWidth: 120 })} />
        </ChartPanel>
        <ChartPanel title="Model confidence" description="Confidence of the predicted class per flow" empty={confidence ? undefined : "No flow was scored"} table={confidence && { columns: ["From", "Flows"], rows: confidence.counts.map((n, i) => [percent(confidence.edges[i], 0), n]) }}>
          {confidence && <Chart label="Distribution of model confidence" height={Math.max(220, barHeight(top.length))} option={histogram(confidence.edges, [{ name: "Flows", color: SERIES[0], counts: confidence.counts }], { format: (v) => percent(v, 0) })} />}
        </ChartPanel>
      </div>
      <Panel title="How this was analysed">
        <Facts columns={3} items={[
          { label: "Classifier", value: d.models?.classifier ? <TextLink href={`/models/${d.models.classifier.id}`}>{`${d.models.classifier.name} v${d.models.classifier.version}`}</TextLink> : "None was active" },
          { label: "Anomaly detector", value: d.models?.anomaly_detector ? <TextLink href={`/models/${d.models.anomaly_detector.id}`}>{`${d.models.anomaly_detector.name} v${d.models.anomaly_detector.version}`}</TextLink> : "None was active" },
          { label: "Time span", value: seconds(d.duration_seconds) },
          { label: "Mean latency per flow", value: d.predictions?.mean_latency_ms_per_row != null ? seconds(d.predictions.mean_latency_ms_per_row / 1000) : "–" },
          { label: "Undecodable packets", value: count(d.undecodable_packets) },
          { label: "Link types", value: d.link_types?.join(", ") || "–" },
          ...entries(d.flows?.not_scored).map(([k, n]) => ({ label: `Not scored: ${humanise(k).toLowerCase()}`, value: count(n) })),
          ...entries(d.flows?.terminations).map(([k, n]) => ({ label: `Ended by ${humanise(k).toLowerCase()}`, value: count(n) })),
        ]} />
        {models.length > 0 && <p className="mt-3 text-xs text-dim">Predictions for packet captures use a model with fewer features, whose definitions were confirmed on the training data. Treat them as leads to check.</p>}
      </Panel>
      <div className="flex flex-wrap gap-2 text-sm">
        <Button asChild><Link href={query("/topology", scope)}><Network />Topology</Link></Button>
        <Button asChild><Link href={query("/assets", scope)}>Hosts</Link></Button>
        <Button asChild><Link href={query("/timeline", scope)}>Timeline</Link></Button>
        {scope.capture && <Button asChild><Link href={query("/correlation", scope)}>Related alerts</Link></Button>}
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- captures */

export function CaptureList() {
  const url = useUrlState();
  const router = useRouter();
  const paging = usePaging(url, { sort: "created_at" });
  const list = useGet("/api/v1/captures", { params: { query: { ...paging, status: url.get("status") as "ready" | undefined } } }, { refetchInterval: (q) => (q.state.data?.items.some((c) => isActive(c.status)) ? 2000 : false) });
  return (
    <>
      <PageHeader title="PCAP Analysis" description="Turn a packet capture into flows, score them and run the detectors. The file stays on this computer and its packets are never sent to a network." />
      <UploadZone<Schemas["CaptureAccepted"]> path="/api/v1/captures" accept={[".pcap", ".pcapng", ".cap"]} title="Drop a packet capture here" fields={[{ name: "name", label: "Name", placeholder: "Name of the file if empty" }]} onDone={(r) => router.push(`/captures/${r.capture.id}`)}>
        PCAP and PCAPNG. Upload only traffic that you are allowed to inspect. Payloads stay in the file; the database keeps flow metadata.
      </UploadZone>
      <Panel title="Captures" flush actions={<FilterSelect url={url} name="status" all="All states" options={optionsOf(["pending", "processing", "ready", "failed"], humanise)} />}>
        <PagedTable label="Captures" query={list} url={url} paging={paging} rowKey={(c) => c.id} href={(c) => `/captures/${c.id}`} noun="captures" empty={<Empty icon={<FileSearch />} title="No capture has been uploaded">Upload one above, or create the labelled demonstration capture as described in the user manual.</Empty>}
          columns={[
            { key: "name", header: "Name", sort: "name", cell: (c) => <span className="block truncate font-medium text-ink">{c.name}</span> }, { key: "status", header: "Status", cell: (c) => <StatusTag status={c.status} /> },
            { key: "packets", header: "Packets", align: "right", cell: (c) => count(c.packet_count) }, { key: "flows", header: "Flows", align: "right", cell: (c) => count(c.flow_count) },
            { key: "size", header: "File size", align: "right", cell: (c) => bytes(c.file.size_bytes), from: "md" }, { key: "span", header: "Time span", align: "right", cell: (c) => between(c.first_packet_at, c.last_packet_at), from: "xl" },
            { key: "first", header: "First packet (UTC)", cell: (c) => <Time at={c.first_packet_at} className="text-xs" />, from: "lg" }, { key: "at", header: "Uploaded (UTC)", sort: "created_at", cell: (c) => <Time at={c.created_at} className="text-xs" />, from: "xl" },
          ]} />
      </Panel>
    </>
  );
}

interface Packets { offset: number; limit: number; packet_count: number; packets: { number: number; time_us: number; captured_bytes: number; wire_bytes: number; link_type: string; summary: string; layers: { name: string; fields: Record<string, string> }[] }[] }
const PACKETS = 50;

function PacketTable({ captureId }: { captureId: string }) {
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState<number>();
  const q = useGet<"/api/v1/captures/{capture_id}/packets", Packets>("/api/v1/captures/{capture_id}/packets", { params: { path: { capture_id: captureId }, query: { offset, limit: PACKETS } } });
  const shown = q.data?.packets.find((p) => p.number === open);
  const go = (n: number) => { setOpen(undefined); setOffset(n); };
  return (
    <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-[minmax(0,1fr)_24rem]">
      <Panel title="Packets" description="Headers read from the stored file" flush>
        <Query query={q}>{(d) => (
          <>
            <Table label="Packets" rows={d.packets} rowKey={(p) => p.number} onRow={(p) => setOpen(p.number)} isSelected={(p) => p.number === open} stale={q.isPlaceholderData} empty={<Empty title="The file has no packets" />}
              columns={[{ key: "n", header: "No.", align: "right", className: "w-20", cell: (p) => count(p.number) }, { key: "time", header: "Time (UTC)", cell: (p) => <span className="text-xs num">{new Date(p.time_us / 1000).toISOString().slice(11, 23)}</span> }, { key: "summary", header: "Summary", cell: (p) => <span className="block truncate font-mono text-xs text-ink">{p.summary}</span> }, { key: "bytes", header: "Bytes", align: "right", cell: (p) => count(p.wire_bytes) }]} />
            <div className="flex items-center justify-between border-t px-3 py-2 text-xs text-dim"><span className="num">{count(d.offset + 1)} to {count(d.offset + d.packets.length)} of {count(d.packet_count)}</span><span className="flex gap-2"><Button size="sm" disabled={offset === 0} onClick={() => go(Math.max(0, offset - PACKETS))}>Previous</Button><Button size="sm" disabled={d.packets.length < PACKETS} onClick={() => go(offset + PACKETS)}>Next</Button></span></div>
          </>
        )}</Query>
      </Panel>
      <Panel title={shown ? `Packet ${count(shown.number)}` : "Packet details"}>
        {shown ? <div className="space-y-4">{shown.layers.map((l, i) => <div key={i}><p className="mb-1 text-xs font-medium text-accent">{l.name}</p><dl>{Object.entries(l.fields).map(([k, v]) => <div key={k} className="flex justify-between gap-4 border-b border-line/60 py-1 font-mono text-xs"><dt className="text-dim">{k}</dt><dd className="min-w-0 break-all text-right">{v}</dd></div>)}</dl></div>)}</div> : <p className="text-sm text-dim">Choose a packet to see its headers.</p>}
      </Panel>
    </div>
  );
}

interface Compatibility { features: { feature: string; status: string; in_capture_model: boolean; unit: string; direction: string; definition: string; note: string | null; evidence: { identity?: string; agreement?: number } | null }[] }

function FeatureParity() {
  const q = useGet<"/api/v1/captures/feature-compatibility", Compatibility>("/api/v1/captures/feature-compatibility");
  return (
    <Panel title="Features calculated from packets" description="Only features whose definition was confirmed on the training data are used by the capture model" flush>
      <Query query={q}>{(d) => <Table label="Feature compatibility" rows={d.features} rowKey={(f) => f.feature} columns={[
        { key: "name", header: "Feature", cell: (f) => <span className="text-ink">{f.feature}</span> }, { key: "status", header: "Definition", cell: (f) => <Badge tone={f.status === "confirmed" ? "good" : f.status === "probable" ? "warn" : "bad"}>{humanise(f.status)}</Badge> },
        { key: "used", header: "Used", cell: (f) => (f.in_capture_model ? "Yes" : "No") }, { key: "definition", header: "Meaning", className: "max-w-none", cell: (f) => <span className="text-xs">{humanise(f.definition)}{f.unit ? `, in ${f.unit}` : ""}{f.note ? `. ${f.note}` : ""}</span>, from: "md" }, { key: "agreement", header: "Rows that agree", align: "right", cell: (f) => percent(f.evidence?.agreement, 2), from: "lg" },
      ]} />}</Query>
    </Panel>
  );
}

export function CaptureDetail() {
  const { id } = useParams<{ id: string }>();
  const url = useUrlState();
  const router = useRouter();
  const path = { params: { path: { capture_id: id } } };
  const q = useGet("/api/v1/captures/{capture_id}", path, { refetchInterval: (s) => (isActive(s.state.data?.status) ? 1500 : false) });
  const jobs = useGet("/api/v1/jobs", { params: { query: { page_size: 20, sort: "created_at" } } }, { enabled: isActive(q.data?.status) });
  const job = jobs.data?.items.find((j) => isActive(j.status) && (j.payload as { capture_id?: string }).capture_id === id);
  const again = useAction(() => unwrap(api().POST("/api/v1/captures/{capture_id}/analyse", path)), { refresh: ["/captures", "/jobs", "/flows", "/detections"], success: "The analysis has started" });
  const remove = useAction(() => api().DELETE("/api/v1/captures/{capture_id}", path), { success: "Capture deleted", onSuccess: () => router.push("/captures") });
  const replay = useAction(() => unwrap(api().POST("/api/v1/monitoring/replays", { body: { capture_id: id, speed: null } })), { refresh: ["/monitoring", "/jobs"], onSuccess: (s) => router.push(`/monitoring/${s.id}`) });
  useCrumb(q.data?.name);
  return (
    <Query query={q} rows={8}>{(c) => {
      const d = details(c.details);
      const ready = c.status === "ready";
      return (
        <>
          <PageHeader title={c.name} meta={<><StatusTag status={c.status} /><span>{bytes(c.file.size_bytes)} {c.file.format.toUpperCase()}</span><span>{c.first_packet_at ? `${time(c.first_packet_at)} to ${time(c.last_packet_at)} UTC` : "No packet time"}</span><CopyText text={c.file.sha256}>SHA-256 {c.file.sha256.slice(0, 12)}</CopyText></>}
            actions={<>
              <Button disabled={!ready} busy={replay.isPending} onClick={() => replay.mutate()}><Rewind />Replay</Button>
              <Confirm trigger={<Button disabled={isActive(c.status)} busy={again.isPending}><RefreshCw />Analyse again</Button>} title="Analyse this capture again?" action="Analyse again" danger={false} onConfirm={() => again.mutate()}>The capture is read again with the models and rules that are active now. Flows that belong to an open case are protected, and the server refuses if it would lose them.</Confirm>
              <ReportButton kind="capture" recordId={c.id} disabled={!ready} />
              <Confirm trigger={<Button variant="danger" size="icon" aria-label="Delete the capture" disabled={isActive(c.status)}><Trash2 /></Button>} title="Delete this capture?" action="Delete capture" onConfirm={() => remove.mutate()}>The file, its flows, detections and alerts are removed. The server refuses when an open case uses them. This cannot be undone.</Confirm>
            </>} />
          {c.status === "failed" && <Notice kind="error" title="The capture could not be analysed">{c.status_message}</Notice>}
          {isActive(c.status) && (job ? <JobStatus id={job.id} title="Packet analysis" onEnd={() => q.refetch()} /> : <Notice>The analysis is waiting for its turn.</Notice>)}
          {ready && <TrafficMetrics d={d} flows={c.flow_count} />}
          <Tabs value={url.get("tab") ?? "overview"} onChange={(tab) => url.set({ tab, sort: null, order: null })} items={[
            { value: "overview", label: "Overview", hidden: !ready, content: <TrafficSummary d={d} scope={{ capture: c.id }} /> },
            { value: "flows", label: "Flows", count: c.flow_count, hidden: !ready, content: <FlowTable url={url} captureId={c.id} title="Flows of this capture" /> },
            { value: "detections", label: "Detections", hidden: !ready, content: <DetectionTable url={url} captureId={c.id} origin="capture" /> },
            { value: "packets", label: "Packets", count: c.packet_count, content: <PacketTable captureId={c.id} /> },
            { value: "features", label: "Feature definitions", content: <FeatureParity /> },
          ]} />
        </>
      );
    }}</Query>
  );
}

/* ---------------------------------------------------------------- one flow */

interface FlowDetails {
  flow: Schemas["FlowSummary"]; features: Record<string, number | null>; observations: { tcp_flags?: Record<string, number>; ttl_min?: number | null; ttl_max?: number | null; tcp_state_hint?: string | null; service_hint_from_port?: string | null };
  prediction: Schemas["PredictionOut"] | null; model: Schemas["ModelSummary"] | null; anomaly: Schemas["AnomalyOut"] | null; source_capture: Schemas["CaptureOut"] | null; session_id: string | null;
  related_flows_between_same_hosts: Flow[]; unavailable: Record<string, string>; prediction_basis: string | null;
}

/** Both directions of the conversation, to the same scale. */
function Directions({ f }: { f: Schemas["FlowSummary"] }) {
  const rows = [{ label: "Packets", a: f.fwd_packets, b: f.bwd_packets, format: count }, { label: "Payload", a: f.fwd_bytes, b: f.bwd_bytes, format: bytes }];
  return (
    <div>
      <div className="mb-4 flex items-center justify-between gap-3"><div className="min-w-0"><p className="text-xs text-dim">Started by</p><Address ip={f.src_ip} port={f.src_port} /></div><span className="text-dim" aria-hidden>→</span><div className="min-w-0 text-right"><p className="text-xs text-dim">Answered by</p><Address ip={f.dst_ip} port={f.dst_port} /></div></div>
      {rows.map((r) => { const max = Math.max(r.a, r.b, 1); return (
        <div key={r.label} className="mb-3"><div className="mb-1 flex justify-between text-xs"><span className="num">{r.format(r.a)}</span><span className="text-dim">{r.label}</span><span className="num">{r.format(r.b)}</span></div>
          <div className="grid grid-cols-2 gap-1"><span className="flex justify-end overflow-hidden rounded-full bg-raised"><span className="h-1.5 rounded-full bg-[#2fa3c7]" style={{ width: `${(r.a / max) * 100}%` }} /></span><span className="overflow-hidden rounded-full bg-raised"><span className="block h-1.5 rounded-full bg-[#9887ef]" style={{ width: `${(r.b / max) * 100}%` }} /></span></div></div>); })}
    </div>
  );
}

export function FlowDetail() {
  const { id } = useParams<{ id: string }>();
  const url = useUrlState();
  const q = useGet<"/api/v1/flows/{flow_id}", FlowDetails>("/api/v1/flows/{flow_id}", { params: { path: { flow_id: Number(id) } } });
  const f = q.data?.flow;
  useCrumb(f ? `Flow ${f.id}` : undefined);
  return (
    <Query query={q} rows={8}>{(d) => {
      const { flow: f, prediction: p, anomaly: a, observations: o } = d;
      const unavailable = Object.entries(d.unavailable);
      const suspicious = p && p.predicted !== "Benign";
      return (
        <>
          <PageHeader title={<span className="font-mono text-lg">{endpoint(f.src_ip, f.src_port)} → {endpoint(f.dst_ip, f.dst_port)}</span>}
            meta={<><Badge>{f.protocol}</Badge><FlowResult flow={{ predicted: p?.predicted ?? null, confidence: p?.confidence ?? null, is_anomaly: a?.is_anomaly ?? null, not_scored_reason: f.not_scored_reason }} /><span>Flow {f.id} in <TextLink href={contextHref(f) ?? "/flows"}>{f.session_id ? "a monitoring session" : (d.source_capture?.name ?? "a capture")}</TextLink></span><span>{time(f.started_at)} UTC</span></>}
            actions={<><Button asChild><Link href={query("/topology", { capture: f.session_id ? null : f.capture_id, session: f.session_id, address: f.src_ip })}><Network />Topology</Link></Button><Button asChild><Link href={query("/timeline", { address: f.src_ip })}>Timeline</Link></Button><CaseButton variant="primary" targets={[{ kind: "flow", id: f.id }]} suggestedTitle={`${suspicious ? `${p.predicted} predicted` : "Flow"} from ${f.src_ip} to ${f.dst_ip}`} suggestedSeverity={suspicious ? "medium" : "low"} /></>} />
          <MetricRow>
            <Metric label="Predicted class" value={p?.predicted ?? "Not scored"} note={p ? `${percent(p.confidence)} confidence` : humanise(f.not_scored_reason)} tone={p ? classColor(p.predicted) : undefined} />
            <Metric label="Anomaly score" value={number(a?.score)} note={a ? `Threshold ${number(a.threshold)}, ${a.is_anomaly ? "unusual" : "usual"}` : "Not compared"} />
            <Metric label="Duration" value={micros(f.duration_us)} note={f.complete ? "Complete" : "Cut off by the capture"} />
            <Metric label="Packets" value={count(f.fwd_packets + f.bwd_packets)} note={`${count(f.fwd_packets)} out, ${count(f.bwd_packets)} back`} /><Metric label="Size on the wire" value={bytes(f.wire_bytes)} /><Metric label="Ended by" value={humanise(f.termination)} />
          </MetricRow>
          <Tabs value={url.get("tab") ?? "summary"} onChange={(tab) => url.set({ tab, sort: null, order: null })} items={[
            { value: "summary", label: "Summary", content: (
              <div className="space-y-5">
                <div className="grid items-start gap-5 lg:grid-cols-2 xl:grid-cols-3">
                  <Panel title="Conversation"><Directions f={f} /></Panel>
                  <Panel title="Observations" description="Read from packet headers"><Facts items={[
                    { label: "TCP flags", value: entries(o.tcp_flags).map(([k, n]) => `${k} ${n}`).join(", ") || "Does not apply" }, { label: "Connection state", value: o.tcp_state_hint ? humanise(o.tcp_state_hint) : "Unknown" },
                    { label: "Time to live", value: o.ttl_min == null ? "Unknown" : o.ttl_min === o.ttl_max ? o.ttl_min : `${o.ttl_min} to ${o.ttl_max}` }, { label: "Usual service of the port", value: o.service_hint_from_port ?? "Unknown" }, { label: "Ended", value: <Time at={f.ended_at} /> },
                  ]} />{o.service_hint_from_port && <p className="mt-2 text-xs text-dim">Taken from the port number. The service itself was not identified.</p>}</Panel>
                  <Panel title="Class probabilities" description={d.model ? `${d.model.name} v${d.model.version}` : undefined} className="lg:col-span-2 xl:col-span-1">{p ? <Probabilities values={p.probabilities} predicted={p.predicted} /> : <Empty title="This flow was not scored" className="py-6">{humanise(f.not_scored_reason)}</Empty>}</Panel>
                </div>
                {d.prediction_basis && <Notice>{d.prediction_basis}</Notice>}
                {unavailable.length > 0 && <Panel title="Not available for this flow"><Facts columns={2} items={unavailable.map(([k, v]) => ({ label: humanise(k), value: v }))} /></Panel>}
                <DetectionTable url={url} flowId={f.id} />
              </div>) },
            { value: "why", label: "Explanation", hidden: !p, content: p && <div className="grid items-start gap-5 xl:grid-cols-3"><div className="xl:col-span-2"><ExplainPrediction predictionId={p.id} /></div><div className="space-y-5"><Feedback prediction={p} /><Disagreement predictionId={p.id} /></div></div> },
            { value: "unusual", label: "Comparison with normal traffic", hidden: !a, content: a && <AnomalyCompare id={a.id} /> },
            { value: "features", label: "Features", content: <FeatureValues features={d.features} imputed={p?.imputed_features} /> },
            { value: "related", label: "Same two hosts", count: d.related_flows_between_same_hosts.length, content: <Panel title={`Other flows between ${f.src_ip} and ${f.dst_ip}`} flush><Table label="Flows between the same hosts" columns={FLOW_COLUMNS} rows={d.related_flows_between_same_hosts} rowKey={(r) => r.id} href={(r) => `/flows/${r.id}`} empty={<Empty title="No other flow between these hosts" />} /></Panel> },
          ]} />
        </>
      );
    }}</Query>
  );
}
