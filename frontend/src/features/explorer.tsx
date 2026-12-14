"use client";

import { useQueries } from "@tanstack/react-query";
import { Expand, RotateCcw } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

import { ClassTag, SeverityTag, StatusTag, Time } from "@/components/domain";
import { Graph, type GraphNodeView } from "@/components/graph";
import { Button } from "@/components/ui/button";
import { Empty, Facts, Failure, Panel } from "@/components/ui/display";
import { api, ApiError } from "@/lib/api";
import { classColor } from "@/lib/domain";
import { count, humanise } from "@/lib/format";
import type { Connections, GraphEdge, GraphNode } from "@/lib/shapes";

export type StartKind = "host" | "flow" | "alert" | "investigation" | "incident";
const KINDS: Record<string, { label: string; color: string; shape: GraphNodeView["shape"]; href: (id: string) => string }> = {
  host: { label: "Host", color: "#2fa3c7", shape: "ellipse", href: (id) => `/assets/${id}` },
  flow: { label: "Flow", color: "#51636e", shape: "round-rectangle", href: (id) => `/flows/${id}` },
  alert: { label: "Alert", color: "#d28e05", shape: "triangle", href: (id) => `/alerts/${id}` },
  detection: { label: "Detection", color: "#9887ef", shape: "diamond", href: (id) => `/detections/${id}` },
  investigation: { label: "Investigation", color: "#338ced", shape: "hexagon", href: (id) => `/investigations/${id}` },
  incident: { label: "Incident", color: "#e24d8b", shape: "hexagon", href: (id) => `/incidents/${id}` },
};
const EXPANDABLE = ["host", "flow", "alert", "investigation", "incident"];
const MAX_STEPS = 8;

/** Records around one start record. Every step asks the API for the stored relations of one more record. */
export function Explorer({ kind, id }: { kind: StartKind; id: string }) {
  const [starts, setStarts] = useState([{ kind, id }]);
  const [pick, setPick] = useState<string>();
  const results = useQueries({
    queries: starts.map((s) => ({
      queryKey: ["/api/v1/hunting/connections", s.kind, s.id],
      queryFn: async () => (await api().GET("/api/v1/hunting/connections/{kind}/{record_id}", { params: { path: { kind: s.kind, record_id: s.id }, query: { limit: 25 } } })).data as unknown as Connections,
    })),
  });
  const loaded = results.map((r) => r.data).filter((d): d is Connections => Boolean(d));
  const stamp = results.map((r) => r.dataUpdatedAt).join();
  const { nodes, edges, views, links } = useMemo(() => {
    const n = new Map<string, GraphNode["data"]>();
    const e = new Map<string, GraphEdge["data"]>();
    for (const d of loaded) { d.elements.nodes.forEach((x) => n.set(x.data.id, x.data)); d.elements.edges.forEach((x) => e.set(x.data.id, x.data)); }
    // A prediction belongs to exactly one flow, so it is shown as the colour of that flow.
    for (const x of [...n.values()].filter((v) => v.kind === "prediction")) {
      const flow = [...e.values()].find((v) => v.target === x.id)?.source;
      if (flow && n.has(flow)) n.set(flow, { ...n.get(flow)!, predicted: x.label, confidence: x.confidence });
      for (const v of [...e.values()]) {
        if (v.target === x.id) e.delete(v.id);
        else if (v.source === x.id) { e.delete(v.id); if (flow) e.set(v.id, { ...v, source: flow }); }
      }
      n.delete(x.id);
    }
    const list = [...n.values()];
    const crowded = list.length > 14;
    return {
      nodes: list, edges: [...e.values()],
      views: list.map((x) => { const k = KINDS[String(x.kind)]; const predicted = x.predicted as string | undefined; return { id: x.id, label: String(x.label).length > 34 ? `${String(x.label).slice(0, 33)}…` : String(x.label), color: predicted && predicted !== "Benign" ? classColor(predicted) : (k?.color ?? "#8494a0"), shape: k?.shape, quiet: crowded && (x.kind === "flow" || x.kind === "detection"), size: x.kind === "flow" ? 16 : 26, ring: starts.some((s) => `${s.kind}:${s.id}` === x.id) ? "#e8edf0" : "#080d10" }; }),
      links: [...e.values()].filter((x) => n.has(x.source) && n.has(x.target)).map((x) => ({ id: x.id, source: x.source, target: x.target, label: crowded ? "" : String(x.label ?? "") })),
    };
    // The answers are compared by the time they arrived.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stamp, starts]);
  const failed = results.find((r) => r.error)?.error as ApiError | undefined;
  const node = nodes.find((n) => n.id === pick);
  const meta = node && KINDS[String(node.kind)];
  const record = node && String(node.record_id ?? node.id.split(":").slice(1).join(":"));
  const expanded = node && starts.some((s) => `${s.kind}:${s.id}` === node.id);
  const cut = [...new Set(loaded.flatMap((d) => d.truncated))];
  if (failed && !loaded.length) return <Panel><Failure error={failed} /></Panel>;
  return (
    <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-[minmax(0,1fr)_21rem]">
      <Panel title="Connected records" description={loaded.length ? `${count(nodes.length)} records, ${count(edges.length)} relations${cut.length ? `. Only the first 25 ${cut.join(", ")} of a record are drawn` : ""}` : undefined} flush actions={starts.length > 1 && <Button size="sm" variant="ghost" onClick={() => { setStarts([{ kind, id }]); setPick(undefined); }}><RotateCcw />Start again</Button>}>
        {loaded.length && nodes.length < 2 ? <Empty title="No connected record" className="h-[32rem]" /> : <Graph label="Connected records" className="h-[32rem] rounded-b-lg" nodes={views} edges={links} selected={pick} onSelect={(p) => setPick(p?.kind === "node" ? p.id : undefined)} />}
      </Panel>
      <div className="space-y-5">
        {node && meta && record ? (
          <Panel title={meta.label} description={String(node.label)}>
            <Facts items={[
              node.severity ? { label: "Severity", value: <SeverityTag severity={String(node.severity)} /> } : null, node.status ? { label: "Status", value: <StatusTag status={String(node.status)} /> } : null, node.predicted ? { label: "Predicted class", value: <ClassTag name={String(node.predicted)} confidence={node.confidence as number} /> } : null,
              node.first_seen ? { label: "First seen", value: <Time at={String(node.first_seen)} /> } : null, node.started_at || node.occurred_at ? { label: "Time", value: <Time at={String(node.started_at ?? node.occurred_at)} /> } : null,
              { label: "Relations shown", value: edges.filter((e) => e.source === node.id || e.target === node.id).length },
            ]} />
            <div className="mt-3 flex flex-wrap gap-2">
              <Button asChild size="sm" variant="primary"><Link href={meta.href(record)}>Open</Link></Button>
              {EXPANDABLE.includes(String(node.kind)) && !expanded && <Button size="sm" disabled={starts.length >= MAX_STEPS} onClick={() => setStarts([...starts, { kind: node.kind as StartKind, id: record }])}><Expand />Show its connections</Button>}
            </div>
            {starts.length >= MAX_STEPS && <p className="mt-2 text-xs text-dim">The graph shows {MAX_STEPS} expanded records at most. Open a record to continue from there.</p>}
          </Panel>
        ) : <Panel title="Reading the graph"><p className="text-sm text-soft">Choose a record to see its details and to add its own connections. Every line is a stored relation. Point at a record to see the names of its neighbours. The colour of a flow is its predicted class.</p></Panel>}
        <Panel title="Records"><ul className="space-y-1.5">{Object.entries(KINDS).filter(([k]) => nodes.some((n) => n.kind === k)).map(([k, m]) => <li key={k} className="flex items-center justify-between text-sm"><span className="flex items-center gap-2"><span className="size-2.5 rounded-[2px]" style={{ background: m.color }} />{m.label}</span><span className="text-xs text-dim num">{count(nodes.filter((n) => n.kind === k).length)}</span></li>)}</ul>
          <ul className="mt-3 max-h-56 space-y-0.5 overflow-y-auto border-t pt-3">{nodes.filter((n) => n.kind !== "flow" && n.kind !== "detection").map((n) => <li key={n.id}><button type="button" onClick={() => setPick(n.id)} className="block w-full truncate rounded-sm px-1.5 py-1 text-left text-xs text-soft hover:bg-raised hover:text-ink"><span className="text-dim">{humanise(String(n.kind))}</span> {String(n.label)}</button></li>)}</ul></Panel>
      </div>
    </div>
  );
}
