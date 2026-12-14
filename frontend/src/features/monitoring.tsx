"use client";

import { CirclePlay, CircleStop, Radio, Rewind, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { PagedTable, Table, type Column } from "@/components/data-table";
import { Path, StatusTag, TextLink, Time } from "@/components/domain";
import { FilterSelect } from "@/components/filters";
import { query } from "@/components/links";
import { useCrumb } from "@/components/shell/shell";
import { Button } from "@/components/ui/button";
import { Badge, Empty, Facts, Loading, Notice, PageHeader, Panel, Query, Tabs } from "@/components/ui/display";
import { CheckField, Field, Input, Select } from "@/components/ui/form";
import { ReportButton } from "@/components/workflow";
import { api, apiUrl, unwrap, useAction, useGet, useInvalidate, type Schemas } from "@/lib/api";
import { between, count, humanise, micros, seconds } from "@/lib/format";
import { isActive, usePaging, useUrlState } from "@/lib/hooks";

import { DetectionTable } from "./detections";
import { useNames } from "./file-analysis";
import { details, FLOW_COLUMNS, FlowTable, TrafficMetrics, TrafficSummary, type Flow } from "./traffic";

type Session = Schemas["SessionOut"];
interface Availability { available: boolean; problems: string[]; administrator: boolean; note: string | null }
interface Interface { name: string; description: string; addresses: string[]; is_up: boolean; speed_mbps: number; capture_available: boolean }
const settingsOf = (s: Session) => s.settings as { speed?: number | null; capture_name?: string; idle_timeout_seconds?: number; max_seconds?: number };

/* ---------------------------------------------------------------- start */

function LivePanel({ running }: { running: Session | undefined }) {
  const router = useRouter();
  const state = useGet<"/api/v1/monitoring/availability", Availability>("/api/v1/monitoring/availability");
  const list = useGet<"/api/v1/monitoring/interfaces", Interface[]>("/api/v1/monitoring/interfaces");
  const [name, setName] = useState("");
  const [minutes, setMinutes] = useState("30");
  const [idle, setIdle] = useState("30");
  const [allowed, setAllowed] = useState(false);
  const start = useAction(() => unwrap(api().POST("/api/v1/monitoring/live", { body: { interface: name, authorised: true, max_seconds: Math.round(Number(minutes) * 60), idle_timeout_seconds: Number(idle) } })), { refresh: ["/monitoring", "/analytics"], onSuccess: (s) => router.push(`/monitoring/${s.id}`) });
  const usable = state.data?.available;
  const interfaces = [...(list.data ?? [])].sort((a, b) => Number(b.is_up) - Number(a.is_up));
  return (
    <Panel title="Monitor an interface" description="Reads packets that this computer sees. Nothing is sent or blocked" actions={state.data && <Badge tone={usable ? "good" : "warn"}>{usable ? "Capture driver ready" : "Not available"}</Badge>}>
      {running ? <Notice title={`A session is running on ${running.interface}`}><Link href={`/monitoring/${running.id}`}>Open it</Link> to watch or stop it. One live session runs at a time.</Notice> : !state.data ? <Loading rows={4} /> : !usable ? (
        <div className="space-y-3">
          <Notice kind="warn" title="Live capture needs the Npcap driver"><ul className="space-y-1">{state.data.problems.map((p) => <li key={p}>{p}</li>)}</ul></Notice>
          <p className="text-sm text-dim">Until then, replay a stored capture: it passes through the same flow, model and detection steps as live traffic.</p>
          <p className="text-xs text-dim">Interfaces found: {interfaces.filter((i) => i.is_up).map((i) => i.name).join(", ") || "none that is connected"}.</p>
        </div>
      ) : (
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); start.mutate(); }}>
          <Field label="Interface" required>{(p) => <Select {...p} value={name} onChange={setName} placeholder="Choose an interface" options={interfaces.map((i) => ({ value: i.name, label: i.name, hint: `${i.description}. ${i.addresses.join(", ") || "No address"}`, disabled: !i.capture_available || !i.is_up }))} />}</Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Stop after (minutes)">{(p) => <Input {...p} inputMode="numeric" value={minutes} onChange={(e) => setMinutes(e.target.value)} />}</Field>
            <Field label="Flow ends after idle seconds">{(p) => <Input {...p} inputMode="numeric" value={idle} onChange={(e) => setIdle(e.target.value)} />}</Field>
          </div>
          <CheckField checked={allowed} onCheckedChange={(v) => setAllowed(v === true)} label="I am authorised to monitor this network" hint="Monitor only networks that are yours or that you have permission to inspect." />
          <Button type="submit" variant="primary" disabled={!allowed || !name || !(Number(minutes) > 0) || !(Number(idle) > 0)} busy={start.isPending}><CirclePlay />Start monitoring</Button>
        </form>
      )}
    </Panel>
  );
}

const SPEEDS = [{ value: "", label: "As fast as possible" }, { value: "1", label: "Original speed" }, { value: "10", label: "10 times faster" }, { value: "60", label: "60 times faster" }, { value: "200", label: "200 times faster" }];

function ReplayPanel() {
  const router = useRouter();
  const url = useUrlState();
  const captures = useGet("/api/v1/captures", { params: { query: { page_size: 100, status: "ready", sort: "created_at" } } });
  const [capture, setCapture] = useState(url.get("capture") ?? "");
  const [speed, setSpeed] = useState("60");
  const start = useAction(() => unwrap(api().POST("/api/v1/monitoring/replays", { body: { capture_id: capture, speed: speed ? Number(speed) : null } })), { refresh: ["/monitoring", "/jobs"], onSuccess: (s) => router.push(`/monitoring/${s.id}`) });
  return (
    <Panel title="Replay a stored capture" description="Reads the file locally through the live pipeline. No packet reaches a network" actions={<Badge tone="blue">Replay</Badge>}>
      {captures.data?.items.length === 0 ? <Empty title="No analysed capture to replay" action={<Button asChild><Link href="/captures">Upload a capture</Link></Button>} className="py-6" /> : (
        <div className="space-y-4">
          <Field label="Capture" required>{(p) => <Select {...p} value={capture} onChange={setCapture} placeholder="Choose a capture" options={(captures.data?.items ?? []).map((c) => ({ value: c.id, label: c.name, hint: `${count(c.packet_count)} packets over ${between(c.first_packet_at, c.last_packet_at)}` }))} />}</Field>
          <Field label="Speed" hint="Pauses between packets are shortened. The measured times inside the flows stay as they were.">{(p) => <Select {...p} value={speed || "max"} onChange={(v) => setSpeed(v === "max" ? "" : v)} options={SPEEDS.map((s) => ({ value: s.value || "max", label: s.label }))} />}</Field>
          <Button variant="primary" disabled={!capture} busy={start.isPending} onClick={() => start.mutate()}><Rewind />Start the replay</Button>
          <p className="text-xs text-dim">A replay repeats recorded traffic. It creates no alerts and is never counted as observed traffic.</p>
        </div>
      )}
    </Panel>
  );
}

function SessionName({ s }: { s: Session }) {
  const names = useNames();
  return <span className="font-medium text-ink">{s.kind === "live" ? s.interface : (names.capture(s.capture_id)?.name ?? settingsOf(s).capture_name ?? "Deleted capture")}</span>;
}

const SESSION_COLUMNS: Column<Session>[] = [
  { key: "name", header: "Interface or capture", cell: (s) => <SessionName s={s} /> },
  { key: "kind", header: "Kind", cell: (s) => <Badge tone={s.kind === "live" ? "good" : "blue"}>{humanise(s.kind)}</Badge> },
  { key: "status", header: "Status", cell: (s) => <StatusTag status={s.status} /> },
  { key: "packets", header: "Packets", align: "right", cell: (s) => count(details(s.statistics).packets), from: "md" },
  { key: "flows", header: "Flows", align: "right", cell: (s) => count(details(s.statistics).flows?.stored), from: "md" },
  { key: "time", header: "Run time", align: "right", cell: (s) => between(s.started_at, s.ended_at), from: "lg" },
  { key: "at", header: "Started (UTC)", sort: "created_at", cell: (s) => <Time at={s.created_at} className="text-xs" />, from: "lg" },
];

export function MonitoringPage() {
  const url = useUrlState();
  const paging = usePaging(url, { sort: "created_at" });
  const list = useGet("/api/v1/monitoring/sessions", { params: { query: { ...paging, kind: url.get("kind") as "live" | undefined } } }, { refetchInterval: 5000 });
  const live = useGet("/api/v1/monitoring/sessions", { params: { query: { kind: "live", page_size: 1 } } }, { refetchInterval: 5000 });
  const running = live.data?.items.find((s) => isActive(s.status));
  return (
    <>
      <PageHeader title="Live Monitoring" description="Watch flows, predictions and detections while traffic is being read. Capture starts only when you start it." />
      <div className="grid items-start gap-5 lg:grid-cols-2"><LivePanel running={running} /><ReplayPanel /></div>
      <Panel title="Sessions" flush actions={<FilterSelect url={url} name="kind" all="Live and replay" options={[{ value: "live", label: "Live only" }, { value: "replay", label: "Replay only" }]} />}>
        <PagedTable label="Monitoring sessions" query={list} url={url} paging={paging} columns={SESSION_COLUMNS} rowKey={(s) => s.id} href={(s) => `/monitoring/${s.id}`} noun="sessions" empty={<Empty icon={<Radio />} title="No session yet" />} />
      </Panel>
    </>
  );
}

/* ---------------------------------------------------------------- one session */

type Pushed = Schemas["FlowSummary"] & { prediction: { id: number; predicted: string; confidence: number } | null; anomaly: { is_anomaly: boolean } | null };
interface Update { type: string; session: Session; completed_flows: Pushed[]; more_flows_waiting: boolean }
type Link = "connecting" | "open" | "retrying" | "closed";
const KEPT = 100;

/** Follows a running session. After an interruption it continues behind the last flow it has seen, so nothing is lost or doubled. */
function useSessionUpdates(id: string, active: boolean) {
  const [session, setSession] = useState<Session>();
  const [flows, setFlows] = useState<Flow[]>([]);
  const [link, setLink] = useState<Link>("connecting");
  const refresh = useInvalidate();
  const refreshRef = useRef(refresh);
  useEffect(() => { refreshRef.current = refresh; }, [refresh]);
  useEffect(() => {
    if (!active) return;
    let socket: WebSocket | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let closed = false;
    let after = 0;
    let tries = 0;
    let waiting: Flow[] = [];
    let latest: Session | undefined;
    // Messages can arrive in quick succession. The page redraws at most twice a second.
    const draw = setInterval(() => {
      if (latest) { setSession(latest); latest = undefined; }
      if (waiting.length) { const add = waiting.reverse(); waiting = []; setFlows((old) => [...add, ...old].slice(0, KEPT)); }
    }, 500);
    const connect = () => {
      if (closed) return;
      socket = new WebSocket(`${apiUrl().replace(/^http/, "ws")}/api/v1/monitoring/sessions/${id}/updates?after=${after}`);
      socket.onopen = () => { tries = 0; setLink("open"); };
      socket.onmessage = (e) => {
        const m = JSON.parse(e.data) as Update;
        latest = m.session;
        for (const f of m.completed_flows) {
          after = Math.max(after, f.id);
          waiting.push({ ...f, predicted: f.prediction?.predicted ?? null, confidence: f.prediction?.confidence ?? null, is_anomaly: f.anomaly?.is_anomaly ?? null });
        }
        if (waiting.length > KEPT) waiting = waiting.slice(-KEPT);
      };
      socket.onclose = (e) => {
        if (closed) return;
        if (e.code === 1000) { setLink("closed"); void refreshRef.current("/monitoring", "/flows", "/detections", "/analytics"); return; }
        if (e.code === 4404 || e.code === 1008) { setLink("closed"); return; }
        tries += 1;
        setLink("retrying");
        timer = setTimeout(connect, Math.min(15_000, 500 * 2 ** tries));
      };
    };
    connect();
    return () => { closed = true; clearInterval(draw); clearTimeout(timer); socket?.close(); };
  }, [id, active]);
  return { session, flows, link };
}

function Provisional({ id }: { id: string }) {
  const q = useGet<"/api/v1/monitoring/sessions/{session_id}/provisional-flows", { flows: { src_ip: string; dst_ip: string; src_port: number | null; dst_port: number | null; protocol: string; started_at: string; duration_us: number; [k: string]: unknown }[] }>("/api/v1/monitoring/sessions/{session_id}/provisional-flows", { params: { path: { session_id: id }, query: { limit: 25 } } }, { refetchInterval: 2000 });
  return (
    <Panel title="Flows in progress" description="Not scored yet: a flow is scored once, after it has ended" flush>
      <Table label="Flows in progress" rows={q.data?.flows} rowKey={(f) => `${f.src_ip}:${f.src_port}-${f.dst_ip}:${f.dst_port}-${f.protocol}-${f.started_at}`} empty={<Empty title="No open flow right now" className="py-6" />}
        columns={[{ key: "path", header: "Connection", cell: (f) => <Path src={f.src_ip} sport={f.src_port} dst={f.dst_ip} dport={f.dst_port} /> }, { key: "p", header: "Protocol", cell: (f) => f.protocol }, { key: "d", header: "Open for", align: "right", cell: (f) => micros(f.duration_us) }]} />
    </Panel>
  );
}

export function SessionDetail() {
  const { id } = useParams<{ id: string }>();
  const url = useUrlState();
  const path = { params: { path: { session_id: id } } };
  const q = useGet("/api/v1/monitoring/sessions/{session_id}", path);
  const names = useNames();
  // The socket keeps running until the server closes it, even when a list was refreshed in between.
  const [follow, setFollow] = useState(false);
  if (!follow && isActive(q.data?.status)) setFollow(true);
  const push = useSessionUpdates(id, follow);
  const stop = useAction(() => unwrap(api().POST("/api/v1/monitoring/live/{session_id}/stop", path)), { refresh: ["/monitoring"], success: "Monitoring stopped" });
  const cancel = useAction((job: string) => api().POST("/api/v1/jobs/{job_id}/cancel", { params: { path: { job_id: job } } }), { refresh: ["/jobs"], success: "Cancellation requested" });
  const name = q.data && (q.data.kind === "live" ? q.data.interface : (names.capture(q.data.capture_id)?.name ?? settingsOf(q.data).capture_name));
  useCrumb(name ?? undefined);
  return (
    <Query query={q} rows={8}>{(stored) => {
      const s = push.session && (isActive(stored.status) || push.link !== "closed") ? push.session : stored;
      const active = isActive(s.status);
      const d = details(s.statistics);
      const live = s.kind === "live";
      const set = settingsOf(s);
      return (
        <>
          <PageHeader title={`${live ? "Live on" : "Replay of"} ${name ?? "a deleted capture"}`}
            meta={<><Badge tone={live ? "good" : "blue"}>{live ? "Live traffic" : "Replay of recorded traffic"}</Badge><StatusTag status={s.status} />{active && <span className="flex items-center gap-1.5" role="status"><span className={push.link === "open" ? "size-1.5 rounded-full bg-good" : "size-1.5 animate-sheen rounded-full bg-medium"} />{push.link === "open" ? "Connected" : push.link === "retrying" ? "Connection lost. Trying again" : "Connecting"}</span>}<span>Run time {between(s.started_at, s.ended_at ?? (active ? new Date().toISOString() : null))}</span></>}
            actions={<>{active && live && <Button variant="danger" busy={stop.isPending} onClick={() => stop.mutate()}><CircleStop />Stop monitoring</Button>}{active && !live && s.job_id && <Button busy={cancel.isPending} onClick={() => cancel.mutate(s.job_id!)}><CircleStop />Stop the replay</Button>}{s.capture_id && <Button asChild><Link href={`/captures/${s.capture_id}`}>Open the capture</Link></Button>}{live && !active && <Button asChild><Link href={query("/alerts", { session: s.id })}>Alerts of this session</Link></Button>}<ReportButton kind="session" recordId={s.id} disabled={active} /></>} />
          {s.error_message && <Notice kind="error" title="The session ended with an error">{s.error_message}</Notice>}
          {s.status === "interrupted" && !s.error_message && <Notice kind="warn">The server stopped during this session. Flows that had ended before are stored.</Notice>}
          {!live && <Notice>These flows repeat a stored capture with today’s models and rules. They are kept apart from observed traffic and create no alerts.</Notice>}
          <TrafficMetrics d={d} />
          {active ? (
            <div className="space-y-5">
              <TrafficSummary d={d} scope={{ session: s.id }} />
              <Panel title="Completed flows" description={`The latest ${KEPT}. All flows are stored and can be searched after the session`} flush>
                <div tabIndex={0} className="max-h-[32rem] overflow-y-auto"><Table label="Completed flows" columns={FLOW_COLUMNS} rows={push.flows} rowKey={(f) => f.id} href={(f) => `/flows/${f.id}`} empty={<Empty title="No flow has ended yet">A flow is complete when its connection closes or stays idle.</Empty>} /></div>
              </Panel>
              {live && <Provisional id={s.id} />}
            </div>
          ) : (
            <Tabs value={url.get("tab") ?? "overview"} onChange={(tab) => url.set({ tab, sort: null, order: null })} items={[
              { value: "overview", label: "Overview", content: d.packets != null ? <TrafficSummary d={d} scope={{ session: s.id }} /> : <Panel><Empty title="The session recorded no traffic" /></Panel> },
              { value: "flows", label: "Flows", count: d.flows?.stored, content: <FlowTable url={url} sessionId={s.id} title="Flows of this session" /> },
              { value: "detections", label: "Detections", content: <DetectionTable url={url} sessionId={s.id} origin={live ? "live" : "replay"} /> },
              { value: "settings", label: "Settings", content: <Panel title="Settings of this session"><Facts columns={2} items={[{ label: "Kind", value: humanise(s.kind) }, live ? { label: "Interface", value: s.interface } : { label: "Speed", value: set.speed ? `${set.speed} times the original` : "As fast as possible" }, set.max_seconds != null && { label: "Time limit", value: seconds(set.max_seconds) }, set.idle_timeout_seconds != null && { label: "Idle time of a flow", value: seconds(set.idle_timeout_seconds) }, { label: "Started", value: <Time at={s.started_at} /> }, { label: "Ended", value: <Time at={s.ended_at} /> }, s.capture_id ? { label: "Capture", value: <TextLink href={`/captures/${s.capture_id}`}>{name ?? "Open"}</TextLink> } : null]} />{live && <p className="mt-3 flex items-center gap-2 text-xs text-dim"><ShieldCheck className="size-3.5" />Started after the analyst confirmed the authorisation to monitor.</p>}</Panel> },
            ]} />
          )}
        </>
      );
    }}</Query>
  );
}
