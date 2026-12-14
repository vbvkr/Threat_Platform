"use client";

import { Archive, FileText, Plus, ShieldCheck, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Chart, ChartPanel } from "@/components/charts/chart";
import { bars, barHeight, byteAxis } from "@/components/charts/options";
import { PagedTable, type Column } from "@/components/data-table";
import { Time } from "@/components/domain";
import { FilterBar, FilterSelect } from "@/components/filters";
import { Button } from "@/components/ui/button";
import { Badge, CopyText, Empty, Facts, Failure, Loading, Metric, MetricRow, Notice, PageHeader, Panel, Query, Segmented, Tabs } from "@/components/ui/display";
import { Checkbox, Field, Input, Select, Switch } from "@/components/ui/form";
import { Confirm, Dialog, Drawer } from "@/components/ui/overlay";
import { CaseButton, DownloadButton } from "@/components/workflow";
import { api, problems, unwrap, useAction, useGet, type Schemas } from "@/lib/api";
import { ALERT_STATUSES, optionsOf, SEVERITIES, SOURCES } from "@/lib/domain";
import { bytes, count, entries, humanise, time } from "@/lib/format";
import { usePaging, useUrlState } from "@/lib/hooks";
import type { Counts } from "@/lib/shapes";

type Report = Schemas["ReportOut"];
type Kind = Schemas["ReportIn"]["kind"];
interface ReportDetails { references?: Record<string, unknown>; limitations?: string[]; main_table_rows?: number; main_table_total?: number }

const KINDS: Record<Kind, { label: string; about: string }> = {
  alerts: { label: "Alerts", about: "Alerts in a time range, with severity, source and status" }, investigation: { label: "Investigation", about: "One case with its findings, evidence, notes and history" }, incident: { label: "Incident", about: "One incident with its investigations, alerts and resolution" },
  capture: { label: "Packet capture", about: "Traffic, predictions and detections of one capture" }, session: { label: "Live session or replay", about: "One monitoring session" }, validation: { label: "Validation run", about: "Detector results against labelled traffic" },
  model_evaluation: { label: "Model evaluation", about: "Measured results of one model" }, model_comparison: { label: "Model comparison", about: "Two or more models side by side" }, dataset_profile: { label: "Dataset profile", about: "Columns, quality and class distribution" }, reanalysis: { label: "Re-analysis", about: "Changed predictions between two runs" },
};
const ORDER = Object.keys(KINDS) as Kind[];
const EVERY = { page_size: 200 };

/* ---------------------------------------------------------------- new report */

/** The records that a report of this kind can be about. */
function useRecords(kind: Kind) {
  const on = (...k: Kind[]) => ({ enabled: k.includes(kind) });
  const p = { params: { query: EVERY } };
  const investigations = useGet("/api/v1/investigations", p, on("investigation"));
  const incidents = useGet("/api/v1/incidents", p, on("incident"));
  const captures = useGet("/api/v1/captures", p, on("capture", "alerts"));
  const sessions = useGet("/api/v1/monitoring/sessions", p, on("session"));
  const validations = useGet("/api/v1/validation-runs", p, on("validation"));
  const models = useGet("/api/v1/ml/models", p, on("model_evaluation", "model_comparison"));
  const datasets = useGet("/api/v1/datasets", p, on("dataset_profile"));
  const analyses = useGet("/api/v1/historical-analyses", p, on("reanalysis"));
  const named = (items: { id: string; name: string; created_at: string }[] | undefined) => items?.map((i) => ({ value: i.id, label: i.name, hint: time(i.created_at) }));
  const cases = (items: Schemas["CaseOut"][] | undefined) => items?.map((c) => ({ value: c.id, label: `${c.reference} ${c.title}`, hint: humanise(c.status) }));
  return {
    investigation: cases(investigations.data?.items), incident: cases(incidents.data?.items), capture: named(captures.data?.items), alerts: named(captures.data?.items), session: sessions.data?.items.map((x) => ({ value: x.id, label: `${humanise(x.kind)}, ${time(x.created_at)}`, hint: humanise(x.status) })), validation: named(validations.data?.items?.filter((v) => v.status === "completed")), reanalysis: named(analyses.data?.items.filter((a) => a.status === "completed")),
    model_evaluation: models.data?.items.map((m) => ({ value: m.id, label: `${m.name} v${m.version}`, hint: humanise(m.target) })), model_comparison: models.data?.items.filter((m) => m.kind !== "anomaly").map((m) => ({ value: m.id, label: `${m.name} v${m.version}`, hint: humanise(m.target) })), dataset_profile: datasets.data?.items.map((d) => ({ value: d.current.id, label: d.name, hint: `${count(d.current.row_count)} rows` })),
  }[kind];
}

function NewReport({ start, onClose }: { start?: Kind; onClose: () => void }) {
  const [kind, setKind] = useState<Kind>(start ?? "alerts");
  const [format, setFormat] = useState<"pdf" | "csv">("pdf");
  const [record, setRecord] = useState("");
  const [models, setModels] = useState<string[]>([]);
  const [filter, setFilter] = useState<Record<string, string>>({});
  const records = useRecords(kind);
  const iso = (local?: string) => (local ? new Date(`${local}:00Z`).toISOString() : undefined);
  const parameters = kind === "model_comparison" ? { model_version_ids: models } : kind === "alerts" ? Object.fromEntries(Object.entries({ ...filter, time_from: iso(filter.time_from), time_to: iso(filter.time_to) }).filter(([, v]) => v)) : {};
  const ready = kind === "alerts" ? !(filter.time_from && filter.time_to && filter.time_from >= filter.time_to) : kind === "model_comparison" ? models.length > 1 : Boolean(record);
  const make = useAction(() => unwrap(api().POST("/api/v1/reports", { body: { kind, format, record_id: kind === "alerts" || kind === "model_comparison" ? null : record, parameters: parameters as never } })), { quiet: true, refresh: ["/reports", "/retention"], success: "Report created", onSuccess: onClose });
  const set = (k: string, v: string | null) => setFilter({ ...filter, [k]: v ?? "" });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="New report" className="max-w-2xl" footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" disabled={!ready} busy={make.isPending} onClick={() => make.mutate()}>Create report</Button></>}>
      <div className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_auto]"><Field label="Report" hint={KINDS[kind].about}>{(p) => <Select {...p} value={kind} onChange={(k) => { setKind(k as Kind); setRecord(""); make.reset(); }} options={optionsOf(ORDER, (k) => KINDS[k as Kind].label)} />}</Field>
          <div><span className="mb-1.5 block text-xs font-medium text-soft">Format</span><Segmented label="Format" value={format} onChange={setFormat} options={[{ value: "pdf", label: "PDF" }, { value: "csv", label: "CSV" }]} /></div></div>
        {kind === "alerts" ? (
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="From (UTC)">{(p) => <Input {...p} type="datetime-local" value={filter.time_from ?? ""} onChange={(e) => set("time_from", e.target.value)} />}</Field><Field label="To (UTC)" error={ready ? undefined : "The end must be after the start"}>{(p) => <Input {...p} type="datetime-local" value={filter.time_to ?? ""} onChange={(e) => set("time_to", e.target.value)} />}</Field>
            <Field label="Severity">{(p) => <Select {...p} value={filter.severity} clearable="All severities" onChange={(v) => set("severity", v)} options={optionsOf(SEVERITIES, humanise)} />}</Field><Field label="Status">{(p) => <Select {...p} value={filter.status} clearable="All statuses" onChange={(v) => set("status", v)} options={optionsOf(ALERT_STATUSES, humanise)} />}</Field>
            <Field label="Source">{(p) => <Select {...p} value={filter.source} clearable="All sources" onChange={(v) => set("source", v)} options={optionsOf(Object.keys(SOURCES), (s) => SOURCES[s].label)} />}</Field><Field label="Capture">{(p) => <Select {...p} value={filter.capture_id} clearable="All captures" onChange={(v) => set("capture_id", v)} options={records ?? []} />}</Field>
          </div>
        ) : kind === "model_comparison" ? (
          <fieldset><legend className="mb-1.5 text-xs font-medium text-soft">Models, at least two</legend><div tabIndex={0} className="max-h-56 space-y-0.5 overflow-y-auto rounded-md border bg-base p-1.5">{records?.map((m) => <label key={m.value} className="flex cursor-pointer items-center gap-2.5 rounded-sm px-2 py-1.5 text-sm hover:bg-raised"><Checkbox checked={models.includes(m.value)} onCheckedChange={(on) => setModels(on ? [...models, m.value] : models.filter((x) => x !== m.value))} /><span className="truncate">{m.label}</span><span className="ml-auto text-xs text-dim">{m.hint}</span></label>)}</div></fieldset>
        ) : records && records.length === 0 ? <Notice title={`No ${KINDS[kind].label.toLowerCase()} is available yet`} /> : <Field label={KINDS[kind].label} required>{(p) => <Select {...p} value={record} onChange={setRecord} options={records ?? []} placeholder={records ? "Choose" : "Loading"} />}</Field>}
        {make.error && <Notice kind="error" title={make.error.message}>{problems(make.error).map((t) => <p key={t}>{t}</p>)}</Notice>}
      </div>
    </Dialog>
  );
}

/* ---------------------------------------------------------------- reports */

const referenceText = (v: unknown) => (Array.isArray(v) ? v.join(", ") : v && typeof v === "object" ? JSON.stringify(v) : String(v ?? "–"));

function ReportDrawer({ report: r, onClose }: { report: Report; onClose: () => void }) {
  const d = r.details as ReportDetails;
  const remove = useAction(() => api().DELETE("/api/v1/reports/{report_id}", { params: { path: { report_id: r.id } } }), { refresh: ["/reports", "/retention"], success: "Report deleted", onSuccess: onClose });
  return (
    <Drawer open onOpenChange={(o) => !o && onClose()} title={r.title} description={`${KINDS[r.kind as Kind]?.label ?? r.kind}, ${r.format.toUpperCase()}`} footer={<><Confirm trigger={<Button variant="danger" busy={remove.isPending}><Trash2 />Delete</Button>} title="Delete this report?" action="Delete report" onConfirm={() => remove.mutate()}>The file is removed. The records it describes are not changed. A report that a case cites as evidence cannot be deleted.</Confirm><CaseButton label="Use as evidence" evidence={{ kind: "report", id: r.id, title: r.title }} suggestedTitle={r.title} /><DownloadButton variant="primary" path={`/api/v1/reports/${r.id}/download`} /></>}>
      <div className="space-y-5">
        <Facts items={[{ label: "Created", value: <><Time at={r.created_at} /> UTC</> }, { label: "Size", value: bytes(r.file.size_bytes) }, { label: "SHA-256", value: <CopyText text={r.file.sha256}>{r.file.sha256.slice(0, 16)}</CopyText> }, d.main_table_total != null ? { label: "Rows in the main table", value: d.main_table_rows === d.main_table_total ? count(d.main_table_rows) : `${count(d.main_table_rows)} of ${count(d.main_table_total)}` } : null]} />
        {d.references && Object.keys(d.references).length > 0 && <div><h3 className="mb-2 text-xs font-medium text-dim">Records and versions used</h3><dl className="space-y-1.5 text-sm">{Object.entries(d.references).map(([k, v]) => <div key={k}><dt className="text-xs text-dim">{humanise(k)}</dt><dd className="break-all font-mono text-xs text-soft">{referenceText(v)}</dd></div>)}</dl></div>}
        {Object.keys(r.parameters).length > 0 && <div><h3 className="mb-2 text-xs font-medium text-dim">Filters</h3><dl className="space-y-1 text-sm">{Object.entries(r.parameters).map(([k, v]) => <div key={k} className="flex justify-between gap-4"><dt className="text-dim">{humanise(k)}</dt><dd className="break-all text-right">{referenceText(v)}</dd></div>)}</dl></div>}
        {d.limitations && d.limitations.length > 0 && <div><h3 className="mb-2 text-xs font-medium text-dim">Limitations stated in the report</h3><ul className="list-disc space-y-1 pl-4 text-sm text-soft">{d.limitations.map((l) => <li key={l}>{l}</li>)}</ul></div>}
      </div>
    </Drawer>
  );
}

export function ReportsPage() {
  const url = useUrlState();
  const [making, setMaking] = useState<{ kind?: Kind }>();
  const [shown, setShown] = useState<Report>();
  const paging = usePaging(url, { sort: "created_at" });
  const list = useGet("/api/v1/reports", { params: { query: { ...paging, kind: url.get("kind"), format: url.get("format") as "pdf" | undefined } } });
  const columns: Column<Report>[] = [
    { key: "title", header: "Report", cell: (r) => <span className="block truncate font-medium text-ink">{r.title}</span> }, { key: "kind", header: "Type", cell: (r) => KINDS[r.kind as Kind]?.label ?? r.kind, from: "md" }, { key: "format", header: "Format", cell: (r) => <Badge tone={r.format === "pdf" ? "accent" : "neutral"}>{r.format.toUpperCase()}</Badge> },
    { key: "size", header: "Size", align: "right", cell: (r) => bytes(r.file.size_bytes), from: "md" }, { key: "at", header: "Created (UTC)", sort: "created_at", cell: (r) => <Time at={r.created_at} className="text-xs" />, from: "lg" },
    { key: "get", header: "", align: "right", className: "w-28", cell: (r) => <span onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}><DownloadButton size="sm" path={`/api/v1/reports/${r.id}/download`}>Save</DownloadButton></span> },
  ];
  return (
    <>
      <PageHeader title="Security Reports" description="Reports are written from stored records, with the record ids, model versions and limitations they rest on." actions={<Button variant="primary" onClick={() => setMaking({})}><Plus />New report</Button>} />
      <div className="grid gap-px overflow-hidden rounded-lg border bg-line sm:grid-cols-2 lg:grid-cols-5">{ORDER.map((k) => <button key={k} type="button" onClick={() => setMaking({ kind: k })} className="group flex flex-col justify-start bg-card px-4 py-3 text-left transition-colors hover:bg-raised focus-visible:outline-offset-[-2px]"><span className="flex items-center gap-2 text-sm font-medium"><FileText className="size-3.5 text-dim group-hover:text-accent" />{KINDS[k].label}</span><span className="mt-1 block text-xs text-dim">{KINDS[k].about}</span></button>)}</div>
      <Panel title="Created reports" flush actions={<FilterBar url={url} keys={["kind", "format"]}><FilterSelect url={url} name="kind" all="All types" options={optionsOf(ORDER, (k) => KINDS[k as Kind].label)} /><FilterSelect url={url} name="format" all="Both formats" options={[{ value: "pdf", label: "PDF" }, { value: "csv", label: "CSV" }]} /></FilterBar>}>
        <PagedTable label="Created reports" query={list} url={url} paging={paging} columns={columns} rowKey={(r) => r.id} onRow={setShown} noun="reports" empty={url.active(["kind", "format"]) ? <Empty title="No report matches these filters" /> : <Empty title="No report yet">Choose a type above. The reports of a capture, a model or a case can also be created on its own page.</Empty>} />
      </Panel>
      {making && <NewReport start={making.kind} onClose={() => setMaking(undefined)} />}
      {shown && <ReportDrawer report={shown} onClose={() => setShown(undefined)} />}
    </>
  );
}

/* ---------------------------------------------------------------- retention */

interface Policy { category: string; enabled: boolean; keep_days: number; action: "delete" | "archive"; description: string; updated_at: string }
interface Preview { generated_at: string; categories: { category: string; enabled: boolean; keep_days: number; action: string; expired: number; protected: number; examples: string[] }[]; total: number; never_removed: string[]; confirmation: string | null }
interface Usage { areas: Record<string, { files: number; bytes: number }>; database_bytes: number; largest_tables: { table: string; bytes: number }[]; disk_free_bytes: number; disk_total_bytes: number }
interface RunResult { removed?: Counts; protected?: Counts; archived_records?: number; archived_categories?: string[] }

function PolicyRow({ policy: p }: { policy: Policy }) {
  const [days, setDays] = useState(String(p.keep_days));
  const save = useAction((change: Partial<Policy>) => unwrap(api().PUT("/api/v1/retention/policies/{category}", { params: { path: { category: p.category } }, body: { enabled: p.enabled, keep_days: p.keep_days, action: p.action, ...change } })), { refresh: ["/retention", "/timeline"], success: `${humanise(p.category)}: saved` });
  const typed = Number(days);
  const valid = Number.isInteger(typed) && typed >= 1 && typed <= 3650;
  const commit = () => { if (valid && typed !== p.keep_days) save.mutate({ keep_days: typed }); else if (!valid) setDays(String(p.keep_days)); };
  return (
    <li className="flex flex-wrap items-center gap-x-6 gap-y-3 border-b px-4 py-3.5 last:border-b-0">
      <Switch aria-label={`${humanise(p.category)}: policy on`} checked={p.enabled} disabled={save.isPending} onCheckedChange={(enabled) => save.mutate({ enabled })} />
      <div className="min-w-56 flex-1"><p className="text-sm font-medium">{humanise(p.category)}</p><p className="mt-0.5 text-xs text-dim">{p.description}</p></div>
      <label className="flex items-center gap-2 text-sm text-soft">Keep<Input type="number" min={1} max={3650} value={days} onChange={(e) => setDays(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === "Enter" && commit()} aria-invalid={!valid} className="w-20" />days</label>
      <Select aria-label="Then" className="w-44" value={p.action} disabled={save.isPending} onChange={(action) => save.mutate({ action: action as "delete" })} options={[{ value: "archive", label: "Archive, then remove" }, { value: "delete", label: "Remove" }]} />
    </li>
  );
}

function Policies() {
  const q = useGet<"/api/v1/retention/policies", { policies: Policy[]; never_removed: string[] }>("/api/v1/retention/policies");
  return <Query query={q} rows={7}>{(d) => (
    <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-[minmax(0,1fr)_22rem]">
      <Panel title="Policies" description="A policy only marks what is old enough. Nothing is removed until you confirm a preview" flush><ul>{d.policies.map((p) => <PolicyRow key={p.category + p.updated_at} policy={p} />)}</ul></Panel>
      <Panel title="Always kept"><ul className="space-y-2.5">{d.never_removed.map((t) => <li key={t} className="flex gap-2.5 text-sm text-soft"><ShieldCheck className="mt-0.5 size-4 shrink-0 text-accent" />{t}</li>)}</ul></Panel>
    </div>)}</Query>;
}

function CleanUp() {
  const url = useUrlState();
  const paging = usePaging(url, { sort: "created_at" });
  const runs = useGet("/api/v1/retention/runs", { params: { query: { page: paging.page, page_size: paging.page_size } } });
  const preview = useAction(async () => (await unwrap(api().POST("/api/v1/retention/preview", { body: {} }))) as unknown as Preview);
  const run = useAction((confirmation: string) => unwrap(api().POST("/api/v1/retention/runs", { body: { confirmation } })), { refresh: [""], success: "The previewed records were removed", onSuccess: () => preview.reset() });
  const p = preview.data;
  const enabled = p?.categories.filter((c) => c.enabled) ?? [];
  const deletes = enabled.some((c) => c.action === "delete" && c.expired);
  return (
    <div className="space-y-5">
      <Panel title="Preview" description="Lists what the enabled policies would remove now. The preview itself changes nothing" actions={<Button busy={preview.isPending} onClick={() => { run.reset(); preview.mutate(); }}>{p ? "Check again" : "Check now"}</Button>}>
        {!p ? <p className="text-sm text-dim">No preview yet.</p> : enabled.length === 0 ? <Empty title="No policy is on" className="py-6">Turn a policy on first.</Empty> : (
          <div className="space-y-4">
            <ul className="divide-y rounded-md border">{enabled.map((c) => <li key={c.category} className="flex flex-wrap items-center gap-x-5 gap-y-1 px-3.5 py-2.5 text-sm"><span className="min-w-44 flex-1 font-medium">{humanise(c.category)}</span><span className="text-dim">older than {c.keep_days} days</span><span className="w-36 text-right num">{count(c.expired)} to {c.action === "archive" ? "archive" : "remove"}</span><span className="w-32 text-right text-soft num">{count(c.protected)} protected</span></li>)}</ul>
            <div className="flex flex-wrap items-center justify-between gap-3"><p className="text-sm text-soft">{p.total ? `${count(p.total)} records are old enough.` : "Nothing is old enough to remove."}</p>
              {p.confirmation && <Confirm trigger={<Button variant="danger" busy={run.isPending}><Trash2 />Remove {count(p.total)} records</Button>} title={`Remove ${count(p.total)} records?`} phrase="remove" action="Remove records" onConfirm={() => run.mutate(p.confirmation!)}>{deletes ? "Some categories are removed without an archive. This cannot be undone." : "The database records are written to an archive file first. Packet files are not archived; their names, sizes and checksums are. The records cannot be loaded back automatically."} If records changed since this preview, the server refuses and you check again.</Confirm>}</div>
          </div>)}
      </Panel>
      <Panel title="Earlier runs" flush>
        <PagedTable label="Earlier runs" query={runs} url={url} paging={paging} rowKey={(r) => r.id} noun="runs" empty={<Empty title="Nothing was removed yet" />} columns={[
          { key: "at", header: "Run (UTC)", cell: (r) => <Time at={r.created_at} /> }, { key: "removed", header: "Removed", cell: (r) => entries((r.result as RunResult).removed ?? {}).map(([k, v]) => `${humanise(k)} ${count(v)}`).join(", ") || "–" }, { key: "protected", header: "Protected", cell: (r) => entries((r.result as RunResult).protected ?? {}).map(([k, v]) => `${humanise(k)} ${count(v)}`).join(", ") || "–", from: "md" },
          { key: "archive", header: "", align: "right", cell: (r) => (r.archive_file_id ? <DownloadButton size="sm" path={`/api/v1/retention/runs/${r.id}/archive`}><Archive className="size-3.5" />Archive</DownloadButton> : <span className="text-xs text-dim">No archive</span>) }]} />
      </Panel>
    </div>
  );
}

const AREA_LABEL: Record<string, string> = { uploads: "Uploaded files", processed: "Processed data", splits: "Training splits", models: "Model artifacts", pcap: "Packet captures", evidence: "Evidence files", reports: "Reports", archive: "Archives", logs: "Job logs", tmp: "Temporary files" };

function Storage() {
  const q = useGet<"/api/v1/retention/usage", Usage>("/api/v1/retention/usage");
  if (q.error) return <Panel><Failure error={q.error} retry={() => q.refetch()} /></Panel>;
  if (!q.data) return <Panel><Loading rows={8} /></Panel>;
  const u = q.data;
  const areas = Object.entries(u.areas).filter(([, a]) => a.bytes > 0).sort((a, b) => b[1].bytes - a[1].bytes);
  const files = Object.values(u.areas).reduce((a, x) => a + x.bytes, 0);
  return (
    <div className="space-y-5">
      <MetricRow className="sm:grid-cols-3 xl:grid-cols-3"><Metric label="Stored files" value={bytes(files)} note={`${count(Object.values(u.areas).reduce((a, x) => a + x.files, 0))} files`} /><Metric label="Database" value={bytes(u.database_bytes)} /><Metric label="Free on this disk" value={bytes(u.disk_free_bytes)} note={`of ${bytes(u.disk_total_bytes)}`} tone={u.disk_free_bytes < 5e9 ? "var(--color-medium)" : undefined} /></MetricRow>
      <div className="grid gap-5 xl:grid-cols-2">
        <ChartPanel title="Files by area" table={{ columns: ["Area", "Files", "Size"], rows: areas.map(([k, a]) => [AREA_LABEL[k] ?? k, count(a.files), bytes(a.bytes)]) }}><Chart label="Files by area" height={barHeight(areas.length)} option={bars(areas.map(([k, a]) => ({ name: AREA_LABEL[k] ?? k, value: a.bytes })), { format: byteAxis })} /></ChartPanel>
        <ChartPanel title="Largest tables" table={{ columns: ["Table", "Size"], rows: u.largest_tables.map((t) => [t.table, bytes(t.bytes)]) }}><Chart label="Largest tables" height={barHeight(Math.min(10, u.largest_tables.length))} option={bars(u.largest_tables.slice(0, 10).map((t) => ({ name: humanise(t.table), value: t.bytes })), { format: byteAxis })} /></ChartPanel>
      </div>
    </div>
  );
}

export function RetentionPage() {
  const url = useUrlState();
  return (
    <>
      <PageHeader title="Retention Settings" description="How long records are kept, what they use on disk, and a checked clean-up that never touches open cases." actions={<Button asChild><Link href="/reports">Reports</Link></Button>} />
      <Tabs value={url.get("tab") ?? "policies"} onChange={(tab) => url.set({ tab })} items={[{ value: "policies", label: "Policies", content: <Policies /> }, { value: "clean", label: "Clean-up", content: <CleanUp /> }, { value: "storage", label: "Storage", content: <Storage /> }]} />
    </>
  );
}
