"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { BookmarkPlus, Pencil, Play, Search, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { PagedTable, Pager, Table, type Column } from "@/components/data-table";
import { SeverityTag, SourceTag, Time } from "@/components/domain";
import { FilterSelect } from "@/components/filters";
import { query } from "@/components/links";
import { Button } from "@/components/ui/button";
import { Empty, Failure, Loading, Notice, PageHeader, Panel, Query, Segmented, Tabs } from "@/components/ui/display";
import { CheckField, Field, Input, Textarea } from "@/components/ui/form";
import { Confirm, Dialog } from "@/components/ui/overlay";
import { CaseButton, DownloadButton, type CaseTarget } from "@/components/workflow";
import { api, type ApiError, unwrap, useAction, useGet, type Page, type Schemas } from "@/lib/api";
import { bytes, count, percent } from "@/lib/format";
import { usePaging, useUrlState, type UrlState } from "@/lib/hooks";
import type { Condition, HuntFields } from "@/lib/shapes";

import { ALERT_COLUMNS } from "./command-centre";
import { ConditionBuilder, ConditionText, conditionOf, draftOf, type DraftGroup } from "./conditions";
import { Explorer, type StartKind } from "./explorer";
import { FLOW_COLUMNS, type Flow } from "./traffic";

type Entity = Schemas["HuntQuery"]["entity"];
interface Hunt { entity: Entity; where: Condition | null; include_replays: boolean; sort?: string | null; order?: "asc" | "desc" }
type Row = Flow | Schemas["AlertOut"] | Schemas["DetectionSummary"] | Schemas["HostOut"];
type Found = Page<Row> & { entity: Entity; milliseconds: number };

const ENTITIES: { value: Entity; label: string }[] = [{ value: "flows", label: "Flows" }, { value: "detections", label: "Detections" }, { value: "alerts", label: "Alerts" }, { value: "hosts", label: "Hosts" }];
const START_SORT: Record<Entity, string> = { flows: "started_at", detections: "occurred_at", alerts: "occurred_at", hosts: "last_seen" };
const HREF: Record<Entity, (id: string | number) => string> = { flows: (id) => `/flows/${id}`, detections: (id) => `/detections/${id}`, alerts: (id) => `/alerts/${id}`, hosts: (id) => `/assets/${id}` };

const leaf = (field: string, op: string, value?: unknown) => ({ field, op, ...(value === undefined ? {} : { value }) }) as Condition;
const EXAMPLES: { name: string; entity: Entity; where: Condition }[] = [
  { name: "Short flows that ended with a reset", entity: "flows", where: { all: [leaf("total_packets", "lte", 3), leaf("termination", "eq", "reset")] } as Condition },
  { name: "Large transfers leaving the private networks", entity: "flows", where: { all: [leaf("src_ip", "in_subnet", "10.0.0.0/8"), leaf("dst_ip", "not_in_subnet", "10.0.0.0/8"), leaf("wire_bytes", "gt", 1000000)] } as Condition },
  { name: "Flows without a prediction", entity: "flows", where: leaf("not_scored_reason", "is_present") },
  { name: "Urgent alerts outside any case", entity: "alerts", where: { all: [leaf("severity", "in", ["high", "critical"]), leaf("in_case", "eq", false)] } as Condition },
];

const DETECTIONS: Column<Schemas["DetectionSummary"]>[] = [
  { key: "severity", header: "Severity", sort: "severity", cell: (d) => <SeverityTag severity={d.severity} />, className: "w-24" }, { key: "title", header: "Detection", cell: (d) => <span className="block truncate text-ink">{d.title}</span> },
  { key: "source", header: "Source", cell: (d) => <SourceTag source={d.source} /> }, { key: "confidence", header: "Confidence", align: "right", sort: "confidence", cell: (d) => percent(d.confidence, 1), from: "lg" }, { key: "time", header: "Traffic time (UTC)", sort: "occurred_at", cell: (d) => <Time at={d.occurred_at} className="text-xs" />, from: "md" },
];
const HOSTS: Column<Schemas["HostOut"]>[] = [
  { key: "ip", header: "Address", cell: (h) => <span className="font-mono text-xs text-ink">{h.ip}</span> }, { key: "src", header: "Flows started", align: "right", sort: "flows_as_source", cell: (h) => count(h.flows_as_source) }, { key: "dst", header: "Received", align: "right", cell: (h) => count(h.flows_as_destination) },
  { key: "bytes", header: "Volume", align: "right", sort: "wire_bytes", cell: (h) => bytes(h.wire_bytes) }, { key: "last", header: "Last seen (UTC)", sort: "last_seen", cell: (h) => <Time at={h.last_seen} className="text-xs" />, from: "md" },
];
const COLUMNS = { flows: FLOW_COLUMNS.map((c) => (c.sort === "duration_us" ? { ...c, sort: "duration_seconds" } : c)), alerts: ALERT_COLUMNS, detections: DETECTIONS, hosts: HOSTS } as unknown as Record<Entity, Column<Row>[]>;

function readHunt(url: UrlState): Hunt | undefined {
  const entity = url.get("entity") as Entity | undefined;
  if (!entity || !(entity in START_SORT)) return undefined;
  let where: Condition | null = null;
  try { where = JSON.parse(url.get("q") ?? "null") as Condition | null; } catch { return undefined; }
  return { entity, where, include_replays: url.flag("replays") };
}
const addressOf = (h: Hunt) => query("/hunting", { entity: h.entity, q: h.where ? JSON.stringify(h.where) : null, replays: h.include_replays || null, sort: h.sort, order: h.sort ? h.order : null });

/* ---------------------------------------------------------------- results */

function target(entity: Entity, row: Row): CaseTarget | undefined {
  if (entity === "detections") return undefined;
  return { kind: entity.slice(0, -1) as "flow", id: String(row.id) };
}

function Results({ hunt, url }: { hunt: Hunt; url: UrlState }) {
  const [chosen, setChosen] = useState<Set<string>>(new Set());
  const [last, setLast] = useState(JSON.stringify(hunt));
  if (last !== JSON.stringify(hunt)) { setLast(JSON.stringify(hunt)); setChosen(new Set()); }
  const paging = usePaging(url, { sort: START_SORT[hunt.entity] });
  const body = { ...hunt, sort: paging.sort, order: paging.order } as Schemas["HuntQuery"];
  const found = useQuery<Found, ApiError>({
    queryKey: ["/api/v1/hunting/search", body, paging.page, paging.page_size], placeholderData: (previous) => (previous?.entity === hunt.entity ? keepPreviousData(previous) : undefined), staleTime: 30_000,
    queryFn: async () => (await unwrap(api().POST("/api/v1/hunting/search", { body: { query: body, page: paging.page, page_size: paging.page_size } }))) as unknown as Found,
  });
  const noun = hunt.entity;
  const targets = [...chosen].map((id) => target(noun, { id } as unknown as Row)).filter((t): t is CaseTarget => Boolean(t));
  return (
    <Panel title="Results" flush description={found.data ? `${count(found.data.total)} ${noun} in ${count(Math.max(1, Math.round(found.data.milliseconds)))} ms` : undefined}
      actions={<>{noun !== "detections" && <CaseButton size="sm" label={chosen.size ? `Investigate ${chosen.size}` : "Investigate"} disabled={!targets.length} targets={targets} />}<DownloadButton size="sm" path="/api/v1/hunting/export" body={{ query: body }} disabled={!found.data?.total}>CSV</DownloadButton></>}>
      {found.error && !found.data ? <Failure error={found.error} retry={() => found.refetch()} /> : (
        <PagedTable label="Results" query={found} url={url} paging={paging} columns={COLUMNS[noun]} rowKey={(r) => r.id} href={(r) => HREF[noun](r.id)} noun={noun} selection={noun === "detections" ? undefined : { ids: chosen, change: setChosen }}
          empty={<Empty title="Nothing matches this search">A missing value never matches a comparison. Use “is missing” to find records without a value.</Empty>} />
      )}
    </Panel>
  );
}

/* ---------------------------------------------------------------- builder */

function SaveDialog({ hunt, saved, onClose }: { hunt: Hunt; saved?: Schemas["SavedSearchOut"]; onClose: () => void }) {
  const [name, setName] = useState(saved?.name ?? "");
  const [description, setDescription] = useState(saved?.description ?? "");
  const body = { name: name.trim(), description, query: hunt as Schemas["HuntQuery"] };
  const save = useAction(() => (saved ? unwrap(api().PUT("/api/v1/hunting/saved-searches/{search_id}", { params: { path: { search_id: saved.id } }, body })) : unwrap(api().POST("/api/v1/hunting/saved-searches", { body }))), { refresh: ["/hunting/saved-searches"], success: "Search saved", onSuccess: onClose });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={saved ? "Edit the saved search" : "Save this search"} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" disabled={!name.trim()} busy={save.isPending} onClick={() => save.mutate()}>Save</Button></>}>
      <div className="space-y-4"><Field label="Name" required>{(p) => <Input {...p} autoFocus value={name} maxLength={150} onChange={(e) => setName(e.target.value)} />}</Field><Field label="What does it look for?">{(p) => <Textarea {...p} value={description} onChange={(e) => setDescription(e.target.value)} />}</Field>
        <div className="rounded-md border bg-base p-3 text-sm text-soft">{hunt.where ? <ConditionText condition={hunt.where} /> : `All ${hunt.entity}`}</div></div>
    </Dialog>
  );
}

function Builder({ info, url, hunt }: { info: HuntFields; url: UrlState; hunt?: Hunt }) {
  const [entity, setEntity] = useState<Entity>(hunt?.entity ?? "flows");
  const [draft, setDraft] = useState<DraftGroup>(() => draftOf(hunt?.where));
  const [replays, setReplays] = useState(hunt?.include_replays ?? false);
  const [problem, setProblem] = useState<string>();
  const [saving, setSaving] = useState<Hunt>();
  const fields = info.entities[entity].fields;
  const read = (): Hunt | undefined => {
    const r = conditionOf(draft, fields);
    setProblem(r.problem);
    return r.problem ? undefined : { entity, where: r.condition, include_replays: replays };
  };
  const run = () => { const h = read(); if (h) url.set({ tab: null, entity: h.entity, q: h.where ? JSON.stringify(h.where) : null, replays: h.include_replays, sort: null, order: null }); };
  return (
    <Panel title="Search" actions={<Segmented label="What to search" value={entity} onChange={(e) => { setEntity(e); setDraft(draftOf(null)); setProblem(undefined); }} options={ENTITIES} />}>
      <form onSubmit={(e) => { e.preventDefault(); run(); }}>
        <ConditionBuilder group={draft} onChange={(g) => { setDraft(g); setProblem(undefined); }} fields={fields} operators={info.operators} emptyText={`No condition: all ${entity} are listed.`} />
        {problem && <p role="alert" className="mt-2 text-sm text-critical">{problem}</p>}
        <div className="mt-4 flex flex-wrap items-center gap-3"><Button type="submit" variant="primary"><Search />Search</Button><Button onClick={() => { const h = read(); if (h) setSaving(h); }}><BookmarkPlus />Save</Button><CheckField label="Include replayed traffic" checked={replays} onCheckedChange={(v) => setReplays(v === true)} /></div>
      </form>
      {saving && <SaveDialog hunt={saving} onClose={() => setSaving(undefined)} />}
    </Panel>
  );
}

function SearchTab({ url }: { url: UrlState }) {
  const info = useGet<"/api/v1/hunting/fields", HuntFields>("/api/v1/hunting/fields", undefined, { staleTime: Infinity });
  const hunt = readHunt(url);
  const key = hunt ? JSON.stringify(hunt) : "new";
  if (info.error) return <Panel><Failure error={info.error} /></Panel>;
  if (!info.data) return <Panel><Loading rows={5} /></Panel>;
  return (
    <div className="space-y-5">
      <Builder key={key} info={info.data} url={url} hunt={hunt} />
      {url.get("q") && !hunt && <Notice kind="warn" title="The search in this address cannot be read" />}
      {hunt ? <Results hunt={hunt} url={url} /> : (
        <Panel title="Starting points" description="Adjust the numbers to your network. A match is a lead, not proof of an attack"><div className="grid gap-2.5 sm:grid-cols-2">{EXAMPLES.map((e) => (
          <Link key={e.name} href={addressOf({ entity: e.entity, where: e.where, include_replays: false })} className="rounded-md border bg-base p-3.5 transition-colors hover:border-line-strong hover:bg-raised"><span className="text-sm font-medium">{e.name}</span><span className="mt-1.5 block text-sm text-soft"><ConditionText condition={e.where} /></span></Link>))}</div></Panel>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- saved and history */

const textOf = (q: unknown) => { const h = q as Hunt; return <span className="line-clamp-3 text-sm text-soft">{h.where ? <ConditionText condition={h.where} /> : `All ${h.entity}`}</span>; };

function Saved() {
  const url = useUrlState();
  const list = useGet("/api/v1/hunting/saved-searches", { params: { query: { page: url.int("page", 1), page_size: 25 } } });
  const [edit, setEdit] = useState<Schemas["SavedSearchOut"]>();
  const remove = useAction((id: string) => api().DELETE("/api/v1/hunting/saved-searches/{search_id}", { params: { path: { search_id: id } } }), { refresh: ["/hunting"], success: "Search deleted" });
  const columns: Column<Schemas["SavedSearchOut"]>[] = [
    { key: "name", header: "Name", cell: (s) => <><span className="block font-medium text-ink">{s.name}</span>{s.description && <span className="text-xs text-dim">{s.description}</span>}</> }, { key: "what", header: "Searches", cell: (s) => ENTITIES.find((e) => e.value === (s.query as unknown as Hunt).entity)?.label },
    { key: "where", header: "Conditions", cell: (s) => textOf(s.query), from: "md" }, { key: "changed", header: "Changed (UTC)", cell: (s) => <Time at={s.updated_at} className="text-xs" />, from: "lg" },
    { key: "do", header: "", align: "right", cell: (s) => <span className="inline-flex gap-1.5"><Button asChild size="sm" variant="primary"><Link href={addressOf(s.query as unknown as Hunt)}><Play />Run</Link></Button><Button size="icon-sm" variant="ghost" aria-label={`Edit ${s.name}`} onClick={() => setEdit(s)}><Pencil /></Button><Confirm trigger={<Button size="icon-sm" variant="ghost" aria-label={`Delete ${s.name}`}><Trash2 /></Button>} title={`Delete “${s.name}”?`} action="Delete" onConfirm={() => remove.mutate(s.id)}>Only the saved search is deleted. No record is changed.</Confirm></span> },
  ];
  return (
    <Panel title="Saved searches" flush><Query query={list}>{(d) => <><Table label="Saved searches" rows={d.items} columns={columns} rowKey={(s) => s.id} empty={<Empty title="No saved search yet">Build a search and choose “Save”.</Empty>} />{d.total > 0 && <Pager page={d.page} pages={d.pages} total={d.total} size={d.page_size} noun="searches" onPage={(page) => url.set({ page })} />}</>}</Query>
      {edit && <SaveDialog hunt={edit.query as unknown as Hunt} saved={edit} onClose={() => setEdit(undefined)} />}</Panel>
  );
}

function SearchHistory() {
  const url = useUrlState();
  const list = useGet("/api/v1/hunting/history", { params: { query: { page: url.int("page", 1), page_size: 25 } } });
  const columns: Column<Schemas["SearchExecutionOut"]>[] = [
    { key: "at", header: "Run (UTC)", cell: (s) => <Time at={s.created_at} className="text-xs" /> }, { key: "what", header: "Searched", cell: (s) => ENTITIES.find((e) => e.value === (s.query as unknown as Hunt).entity)?.label }, { key: "where", header: "Conditions", cell: (s) => textOf(s.query), from: "md" },
    { key: "total", header: "Found then", align: "right", cell: (s) => count(s.total) }, { key: "ms", header: "Time", align: "right", cell: (s) => `${count(Math.max(1, Math.round(s.milliseconds)))} ms`, from: "lg" },
    { key: "do", header: "", align: "right", cell: (s) => <Button asChild size="sm"><Link href={addressOf(s.query as unknown as Hunt)}><Play />Run again</Link></Button> },
  ];
  return <Panel title="Earlier searches" flush><Query query={list}>{(d) => <><Table label="Earlier searches" rows={d.items} columns={columns} rowKey={(s) => s.id} empty={<Empty title="No search was run yet" />} />{d.total > 0 && <Pager page={d.page} pages={d.pages} total={d.total} size={d.page_size} noun="searches" onPage={(page) => url.set({ page })} />}</>}</Query></Panel>;
}

/* ---------------------------------------------------------------- connections */

const STARTS: { value: StartKind; label: string }[] = [{ value: "host", label: "Host" }, { value: "flow", label: "Flow" }, { value: "alert", label: "Alert" }, { value: "investigation", label: "Investigation" }, { value: "incident", label: "Incident" }];

function ConnectionsTab({ url }: { url: UrlState }) {
  const kind = url.get("kind") as StartKind | undefined;
  const id = url.get("id");
  const pick = STARTS.some((s) => s.value === kind) ? kind! : undefined;
  if (pick && id) return <div className="space-y-4"><Button size="sm" onClick={() => url.set({ kind: null, id: null })}>Choose another start record</Button><Explorer key={`${pick}${id}`} kind={pick} id={id} /></div>;
  return <StartPicker url={url} kind={pick ?? "alert"} />;
}

function StartPicker({ url, kind }: { url: UrlState; kind: StartKind }) {
  const params = { params: { query: { page_size: 20 } } };
  const alerts = useGet("/api/v1/alerts", params, { enabled: kind === "alert" });
  const hosts = useGet("/api/v1/hosts", params, { enabled: kind === "host" });
  const flows = useGet("/api/v1/flows", params, { enabled: kind === "flow" });
  const investigations = useGet("/api/v1/investigations", params, { enabled: kind === "investigation" });
  const incidents = useGet("/api/v1/incidents", params, { enabled: kind === "incident" });
  const items: { id: string | number; label: string; note?: string }[] | undefined =
    kind === "alert" ? alerts.data?.items.map((a) => ({ id: a.id, label: a.title, note: a.severity })) : kind === "host" ? hosts.data?.items.map((h) => ({ id: h.id, label: h.ip, note: `${count(h.flows_as_source + h.flows_as_destination)} flows` }))
      : kind === "flow" ? flows.data?.items.map((f) => ({ id: f.id, label: `${f.src_ip} → ${f.dst_ip}:${f.dst_port ?? ""}`, note: f.predicted ?? undefined })) : (kind === "incident" ? incidents : investigations).data?.items.map((c) => ({ id: c.id, label: c.title, note: c.reference }));
  return (
    <Panel title="Start from a record" description="The newest records are listed. Every record page also has an “Explore connections” action" actions={<FilterSelect url={url} name="kind" all="Alert" options={STARTS.filter((s) => s.value !== "alert")} />}>
      {!items ? <Loading rows={6} /> : items.length === 0 ? <Empty title="No record of this kind yet" /> : <ul className="grid gap-1 sm:grid-cols-2">{items.map((i) => <li key={i.id}><button type="button" onClick={() => url.set({ kind, id: String(i.id) })} className="flex w-full items-center justify-between gap-3 rounded-md px-2.5 py-2 text-left text-sm hover:bg-raised"><span className="truncate">{i.label}</span><span className="shrink-0 text-xs text-dim">{i.note}</span></button></li>)}</ul>}
    </Panel>
  );
}

export function HuntingPage() {
  const url = useUrlState();
  const tab = url.get("tab") ?? (url.get("kind") && url.get("id") ? "connections" : "search");
  return (
    <>
      <PageHeader title="Threat Hunting" description="Search stored flows, detections, alerts and hosts with combined conditions, and follow the relations between records." />
      <Tabs value={tab} onChange={(t) => url.set({ tab: t, kind: null, id: null, sort: null, order: null })} items={[
        { value: "search", label: "Search", content: <SearchTab url={url} /> }, { value: "connections", label: "Connections", content: <ConnectionsTab url={url} /> },
        { value: "saved", label: "Saved searches", content: <Saved /> }, { value: "history", label: "History", content: <SearchHistory /> },
      ]} />
    </>
  );
}
