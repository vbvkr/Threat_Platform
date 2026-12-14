"use client";

import { ArrowRight, FileCheck2, FilePlus2, Link2Off, NotebookPen, Pencil, Plus, Siren } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { PagedTable, type Column } from "@/components/data-table";
import { SeverityTag, StatusTag, TextLink, Time } from "@/components/domain";
import { FilterBar, FilterSelect, FilterText } from "@/components/filters";
import { query } from "@/components/links";
import { useCrumb } from "@/components/shell/shell";
import { Button } from "@/components/ui/button";
import { Badge, CopyText, Empty, Facts, Metric, MetricRow, Notice, PageHeader, Panel, Query, Tabs } from "@/components/ui/display";
import { Checkbox, Field, Input, Select, Textarea } from "@/components/ui/form";
import { Confirm, Dialog } from "@/components/ui/overlay";
import { CaseLink, DownloadButton, ReportButton, UploadZone } from "@/components/workflow";
import { api, unwrap, useAction, useGet, useInvalidate, type Schemas } from "@/lib/api";
import { CASE_STATUSES, optionsOf, SEVERITIES } from "@/lib/domain";
import { ago, bytes, count, endpoint, humanise, time } from "@/lib/format";
import { usePaging, useUrlState } from "@/lib/hooks";
import type { CaseStatistics } from "@/lib/shapes";

import { Explorer } from "./explorer";
import { TimelineList } from "./timeline";

type Case = Schemas["CaseDetail"];
type Kind = "investigations" | "incidents";
type Severity = Schemas["InvestigationIn"]["severity"];

const TEXT = {
  investigations: { title: "Investigations", one: "investigation", about: "Collect alerts, flows, hosts and files that belong together, write down what you find, and decide." },
  incidents: { title: "Incidents", one: "incident", about: "Cases that need a coordinated response. An incident links one or more investigations." },
};
const REFRESH = ["/investigations", "/incidents", "/alerts", "/alert-groups", "/analytics", "/timeline", "/hunting"];
const VERDICTS = [{ value: "confirmed_malicious", label: "Confirmed malicious" }, { value: "suspicious", label: "Suspicious" }, { value: "benign", label: "Benign" }, { value: "inconclusive", label: "Inconclusive" }];
const VERDICT_TONE = { confirmed_malicious: "bad", suspicious: "warn", benign: "good", inconclusive: "neutral" } as const;

/** Both kinds of case share one contract, so one call serves both paths. */
const at = <S extends string>(kind: Kind, rest: S) => `/api/v1/${kind}/{case_id}${rest}` as `/api/v1/investigations/{case_id}${S}`;
const pathOf = (id: string) => ({ params: { path: { case_id: id } } });

/* ---------------------------------------------------------------- list */

const COLUMNS: Column<Schemas["CaseOut"]>[] = [
  { key: "ref", header: "Reference", cell: (c) => <span className="font-mono text-xs">{c.reference}</span>, className: "w-24" },
  { key: "title", header: "Title", sort: "title", cell: (c) => <span className="block truncate font-medium text-ink">{c.title}</span> },
  { key: "severity", header: "Severity", sort: "severity", cell: (c) => <SeverityTag severity={c.severity} /> }, { key: "status", header: "Status", cell: (c) => <StatusTag status={c.status} /> },
  { key: "owner", header: "Owner", cell: (c) => c.owner ?? <span className="text-dim">Nobody</span>, from: "md" },
  { key: "created", header: "Opened (UTC)", sort: "created_at", cell: (c) => <Time at={c.created_at} className="text-xs" />, from: "xl" }, { key: "updated", header: "Last change", sort: "updated_at", cell: (c) => ago(c.updated_at), from: "lg" },
];

function CreateDialog({ kind, open, onOpenChange, investigations = [] }: { kind: Kind; open: boolean; onOpenChange: (o: boolean) => void; investigations?: Schemas["CaseOut"][] }) {
  const router = useRouter();
  const first = investigations[0];
  const [form, setForm] = useState({ title: first?.title ?? "", severity: first?.severity ?? "medium", owner: first?.owner ?? "", description: "" });
  const [linked, setLinked] = useState<string[]>(investigations.map((i) => i.id));
  const cases = useGet("/api/v1/investigations", { params: { query: { page_size: 50, sort: "updated_at" } } }, { enabled: open && kind === "incidents" && !investigations.length });
  const options = investigations.length ? investigations : (cases.data?.items.filter((c) => c.status !== "closed") ?? []);
  const save = useAction(() => {
    const body = { title: form.title.trim(), severity: form.severity as Severity, owner: form.owner.trim() || null, description: form.description, alert_ids: [] };
    return kind === "incidents" ? unwrap(api().POST("/api/v1/incidents", { body: { ...body, investigation_ids: linked } })) : unwrap(api().POST("/api/v1/investigations", { body }));
  }, { refresh: REFRESH, onSuccess: (c) => { onOpenChange(false); router.push(`/${kind}/${c.id}`); } });
  const set = (part: Partial<typeof form>) => setForm({ ...form, ...part });
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={`New ${TEXT[kind].one}`} footer={<><Button onClick={() => onOpenChange(false)}>Cancel</Button><Button variant="primary" disabled={!form.title.trim()} busy={save.isPending} onClick={() => save.mutate()}>Create</Button></>}>
      <div className="space-y-4">
        <Field label="Title" required>{(p) => <Input {...p} value={form.title} maxLength={200} onChange={(e) => set({ title: e.target.value })} />}</Field>
        <div className="grid gap-4 sm:grid-cols-2"><Field label="Severity">{(p) => <Select {...p} value={form.severity} onChange={(severity) => set({ severity })} options={optionsOf(SEVERITIES, humanise)} />}</Field><Field label="Owner" hint="A name or a team. There are no accounts.">{(p) => <Input {...p} value={form.owner} maxLength={100} onChange={(e) => set({ owner: e.target.value })} />}</Field></div>
        <Field label="Description">{(p) => <Textarea {...p} value={form.description} onChange={(e) => set({ description: e.target.value })} />}</Field>
        {kind === "incidents" && options.length > 0 && <fieldset><legend className="mb-1.5 text-xs font-medium text-soft">Linked investigations</legend><div tabIndex={0} className="max-h-44 space-y-0.5 overflow-y-auto rounded-md border bg-base p-1.5">{options.map((c) => <label key={c.id} className="flex cursor-pointer items-center gap-2.5 rounded-sm px-2 py-1.5 text-sm hover:bg-raised"><Checkbox checked={linked.includes(c.id)} onCheckedChange={(on) => setLinked(on ? [...linked, c.id] : linked.filter((x) => x !== c.id))} /><span className="font-mono text-xs text-dim">{c.reference}</span><span className="truncate">{c.title}</span></label>)}</div></fieldset>}
      </div>
    </Dialog>
  );
}

function CaseList({ kind }: { kind: Kind }) {
  const url = useUrlState();
  const paging = usePaging(url, { sort: "updated_at" });
  const [open, setOpen] = useState(false);
  const list = useGet(`/api/v1/${kind}` as "/api/v1/investigations", { params: { query: { ...paging, status: url.get("status") as "open" | undefined, severity: url.get("severity") as "low" | undefined, owner: url.get("owner"), search: url.get("search") } } });
  const statistics = useGet<"/api/v1/analytics/cases", Record<Kind, CaseStatistics>>("/api/v1/analytics/cases");
  const s = statistics.data?.[kind];
  const t = TEXT[kind];
  return (
    <>
      <PageHeader title={t.title} description={t.about} actions={<Button variant="primary" onClick={() => setOpen(true)}><Plus />New {t.one}</Button>} />
      <MetricRow className="sm:grid-cols-2 xl:grid-cols-4">
        <Metric label="Open" value={count(s && (s.by_status.open ?? 0) + (s.by_status.in_progress ?? 0) + (s.by_status.contained ?? 0))} /><Metric label="In progress" value={count(s && (s.by_status.in_progress ?? 0))} />
        <Metric label="Resolved or closed" value={count(s && (s.by_status.resolved ?? 0) + (s.by_status.closed ?? 0))} /><Metric label="Mean time to resolve" value={s?.mean_hours_to_resolve != null ? (s.mean_hours_to_resolve < 1 ? `${Math.max(1, Math.round(s.mean_hours_to_resolve * 60))} min` : `${s.mean_hours_to_resolve.toFixed(1)} h`) : "–"} />
      </MetricRow>
      <Panel title={t.title} flush actions={<FilterBar url={url} keys={["search", "status", "severity", "owner"]}>
        <FilterText url={url} name="search" placeholder={`Search ${kind}`} /><FilterText url={url} name="owner" placeholder="Owner" className="w-32" /><FilterSelect url={url} name="status" all="All statuses" options={optionsOf(CASE_STATUSES.filter((x) => kind === "incidents" || x !== "contained"), humanise)} /><FilterSelect url={url} name="severity" all="All severities" options={optionsOf(SEVERITIES, humanise)} /></FilterBar>}>
        <PagedTable label={t.title} query={list} url={url} paging={paging} columns={COLUMNS} rowKey={(c) => c.id} href={(c) => `/${kind}/${c.id}`} noun={kind}
          empty={url.active(["search", "status", "severity", "owner"]) ? <Empty title="No case matches these filters" /> : <Empty title={`No ${t.one} yet`} action={<><Button variant="primary" onClick={() => setOpen(true)}><Plus />New {t.one}</Button><Button asChild><Link href="/alerts">Start from an alert</Link></Button></>}>{kind === "incidents" ? "Escalate an investigation, or open an incident directly." : "Choose “Investigate” on an alert, a flow or a host, and the record is linked for you."}</Empty>} />
      </Panel>
      {open && <CreateDialog kind={kind} open={open} onOpenChange={setOpen} />}
    </>
  );
}
export const InvestigationList = () => <CaseList kind="investigations" />;
export const IncidentList = () => <CaseList kind="incidents" />;

/* ---------------------------------------------------------------- status */

function StatusChange({ c, kind }: { c: Case; kind: Kind }) {
  const [resolving, setResolving] = useState(false);
  const [text, setText] = useState("");
  const set = useAction(({ status, resolution }: { status: string; resolution?: string }) => unwrap(api().POST(at(kind, "/status"), { ...pathOf(c.id), body: { status: status as "open", resolution: resolution ?? null } })), { refresh: REFRESH, success: (r) => `Status: ${humanise(r.status)}`, onSuccess: () => { setResolving(false); setText(""); } });
  const label: Record<string, string> = { in_progress: c.status === "resolved" || c.status === "closed" ? "Reopen" : "Start work", open: "Back to open", contained: "Contained", resolved: "Resolve", closed: "Close" };
  return (
    <>
      {c.allowed_statuses.map((s) => <Button key={s} busy={set.isPending && set.variables?.status === s} onClick={() => (s === "resolved" ? setResolving(true) : set.mutate({ status: s }))}>{label[s] ?? humanise(s)}</Button>)}
      <Dialog open={resolving} onOpenChange={setResolving} title={`Resolve ${c.reference}`} description="The resolution is kept with the case and appears in its report." footer={<><Button onClick={() => setResolving(false)}>Cancel</Button><Button variant="primary" disabled={!text.trim()} busy={set.isPending} onClick={() => set.mutate({ status: "resolved", resolution: text.trim() })}>Resolve</Button></>}>
        <Field label="What was found, and what was done?" required>{(p) => <Textarea {...p} value={text} onChange={(e) => setText(e.target.value)} autoFocus />}</Field>
      </Dialog>
    </>
  );
}

function EditDialog({ c, kind, onClose }: { c: Case; kind: Kind; onClose: () => void }) {
  const [form, setForm] = useState({ title: c.title, severity: c.severity, owner: c.owner ?? "", description: c.description });
  const save = useAction(() => unwrap(api().PATCH(at(kind, ""), { ...pathOf(c.id), body: { title: form.title.trim(), severity: form.severity as Severity, owner: form.owner.trim() || null, description: form.description } })), { refresh: REFRESH, success: "Saved", onSuccess: onClose });
  const set = (part: Partial<typeof form>) => setForm({ ...form, ...part });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Edit ${c.reference}`} footer={<><Button onClick={onClose}>Cancel</Button><Button variant="primary" disabled={!form.title.trim()} busy={save.isPending} onClick={() => save.mutate()}>Save</Button></>}>
      <div className="space-y-4">
        <Field label="Title" required>{(p) => <Input {...p} value={form.title} maxLength={200} onChange={(e) => set({ title: e.target.value })} />}</Field>
        <div className="grid gap-4 sm:grid-cols-2"><Field label="Severity">{(p) => <Select {...p} value={form.severity} onChange={(severity) => set({ severity })} options={optionsOf(SEVERITIES, humanise)} />}</Field><Field label="Owner">{(p) => <Input {...p} value={form.owner} maxLength={100} onChange={(e) => set({ owner: e.target.value })} />}</Field></div>
        <Field label="Description">{(p) => <Textarea {...p} value={form.description} className="min-h-32" onChange={(e) => set({ description: e.target.value })} />}</Field>
      </div>
    </Dialog>
  );
}

/* ---------------------------------------------------------------- linked records */

interface Snapshot { id: string | number; title?: string; severity?: string; source?: string; src_ip?: string; dst_ip?: string; src_port?: number | null; dst_port?: number | null; protocol?: string; ip?: string; occurred_at?: string; started_at?: string; reference?: string }
type LinkRow = Schemas["LinkOut"];
const linkHref = (l: LinkRow) => (l.alert_id ? `/alerts/${l.alert_id}` : l.flow_id ? `/flows/${l.flow_id}` : l.host_id ? `/assets/${l.host_id}` : l.investigation_id ? `/investigations/${l.investigation_id}` : undefined);
const linkText = (l: LinkRow) => { const s = l.snapshot as unknown as Snapshot; return s.title ?? (l.kind === "flow" ? `${endpoint(s.src_ip, s.src_port)} → ${endpoint(s.dst_ip, s.dst_port)} ${s.protocol}` : s.ip ?? String(s.id)); };

function Links({ c, kind, editable }: { c: Case; kind: Kind; editable: boolean }) {
  const remove = useAction((link_id: number) => api().DELETE(at(kind, "/links/{link_id}"), { params: { path: { case_id: c.id, link_id } } }), { refresh: REFRESH, success: "Link removed" });
  const groups = (["investigation", "alert", "flow", "host"] as const).map((k) => ({ k, items: c.links.filter((l) => l.kind === k) })).filter((g) => g.items.length);
  return (
    <Panel title="Linked records" description="A snapshot is kept, so the case stays readable when a record is deleted later">
      {groups.length === 0 ? <Empty title="Nothing is linked yet" className="py-6" action={<><Button asChild size="sm"><Link href="/alerts">Alerts</Link></Button><Button asChild size="sm"><Link href="/flows">Flows</Link></Button><Button asChild size="sm"><Link href="/assets">Hosts</Link></Button></>}>Choose “Investigate” on a record, then “Existing investigation”.</Empty> : (
        <div className="space-y-5">{groups.map(({ k, items }) => (
          <div key={k}><p className="mb-1.5 text-xs font-medium text-dim">{humanise(k)}s ({items.length})</p>
            <ul className="max-h-80 space-y-0.5 overflow-y-auto">{items.map((l) => { const s = l.snapshot as unknown as Snapshot; const href = linkHref(l); return (
              <li key={l.id} className="group flex items-center gap-2.5 rounded-md px-2 py-1.5 hover:bg-raised">
                {s.severity && <SeverityTag severity={s.severity} />}{href ? <Link href={href} className={k === "alert" || k === "investigation" ? "min-w-0 flex-1 truncate text-sm hover:text-accent" : "min-w-0 flex-1 truncate font-mono text-xs hover:text-accent"}>{linkText(l)}</Link> : <span className="min-w-0 flex-1 truncate text-sm text-dim">{linkText(l)} (deleted)</span>}
                <span className="shrink-0 text-xs text-dim num">{s.occurred_at || s.started_at ? time(s.occurred_at ?? s.started_at) : ""}</span>
                {editable && <Confirm trigger={<Button variant="ghost" size="icon-sm" aria-label="Remove the link"><Link2Off /></Button>} title="Remove this link?" action="Remove link" onConfirm={() => remove.mutate(l.id)}>The record itself stays. The removal is written to the history.</Confirm>}
              </li>); })}</ul></div>))}</div>
      )}
    </Panel>
  );
}

/* ---------------------------------------------------------------- notes, findings, evidence */

function Findings({ c, kind, editable }: { c: Case; kind: Kind; editable: boolean }) {
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ title: "", description: "", severity: "medium", verdict: "suspicious" });
  const save = useAction(() => unwrap(api().POST(at(kind, "/findings"), { ...pathOf(c.id), body: { title: form.title.trim(), description: form.description, severity: form.severity as Severity, verdict: form.verdict as "benign" } })), { refresh: REFRESH, success: "Finding added", onSuccess: () => { setOpen(false); setForm({ title: "", description: "", severity: "medium", verdict: "suspicious" }); } });
  const set = (part: Partial<typeof form>) => setForm({ ...form, ...part });
  return (
    <Panel title="Findings" description="Your conclusions, kept apart from what detectors reported" actions={editable && <Button size="sm" onClick={() => setOpen(true)}><Plus />Finding</Button>}>
      {c.findings.length === 0 ? <p className="text-sm text-dim">No conclusion has been written down yet.</p> : <ul className="space-y-3">{c.findings.map((f) => <li key={f.id} className="rounded-md border bg-base px-3.5 py-3"><div className="flex flex-wrap items-center gap-2"><Badge tone={VERDICT_TONE[f.verdict as "benign"]}>{humanise(f.verdict)}</Badge><SeverityTag severity={f.severity} /><span className="text-sm font-medium">{f.title}</span></div>{f.description && <p className="mt-1.5 whitespace-pre-wrap text-sm text-soft">{f.description}</p>}<p className="mt-1.5 text-xs text-dim"><Time at={f.created_at} /> UTC</p></li>)}</ul>}
      <Dialog open={open} onOpenChange={setOpen} title="Add a finding" footer={<><Button onClick={() => setOpen(false)}>Cancel</Button><Button variant="primary" disabled={!form.title.trim()} busy={save.isPending} onClick={() => save.mutate()}>Add finding</Button></>}>
        <div className="space-y-4"><Field label="Finding" required>{(p) => <Input {...p} value={form.title} maxLength={200} onChange={(e) => set({ title: e.target.value })} />}</Field>
          <div className="grid gap-4 sm:grid-cols-2"><Field label="Verdict">{(p) => <Select {...p} value={form.verdict} onChange={(verdict) => set({ verdict })} options={VERDICTS} />}</Field><Field label="Severity">{(p) => <Select {...p} value={form.severity} onChange={(severity) => set({ severity })} options={optionsOf(SEVERITIES, humanise)} />}</Field></div>
          <Field label="Reasoning">{(p) => <Textarea {...p} value={form.description} onChange={(e) => set({ description: e.target.value })} placeholder="Which evidence supports this?" />}</Field></div>
      </Dialog>
    </Panel>
  );
}

function Notes({ c, kind, editable }: { c: Case; kind: Kind; editable: boolean }) {
  const [text, setText] = useState("");
  const save = useAction(() => unwrap(api().POST(at(kind, "/notes"), { ...pathOf(c.id), body: { text: text.trim() } })), { refresh: REFRESH, onSuccess: () => setText("") });
  return (
    <Panel title="Notes">
      {editable && <form className="mb-4" onSubmit={(e) => { e.preventDefault(); if (text.trim()) save.mutate(); }}><Textarea aria-label="New note" value={text} onChange={(e) => setText(e.target.value)} placeholder="What did you check, and what did you see?" /><div className="mt-2 flex justify-end"><Button type="submit" size="sm" variant="primary" disabled={!text.trim()} busy={save.isPending}><NotebookPen />Add note</Button></div></form>}
      {c.notes.length === 0 ? <p className="text-sm text-dim">No notes yet.</p> : <ol className="space-y-3">{[...c.notes].reverse().map((n) => <li key={n.id} className="border-l-2 border-line-strong pl-3"><p className="whitespace-pre-wrap text-sm">{n.text}</p><p className="mt-0.5 text-xs text-dim"><Time at={n.created_at} /> UTC</p></li>)}</ol>}
    </Panel>
  );
}

const EVIDENCE_HREF: Record<string, string> = { capture: "/captures/", validation: "/validation/", reanalysis: "/reanalysis/" };

function EvidenceRow({ c, kind, e }: { c: Case; kind: Kind; e: Schemas["EvidenceOut"] }) {
  const verify = useAction(() => unwrap(api().GET(at(kind, "/evidence/{evidence_id}/verify"), { params: { path: { case_id: c.id, evidence_id: e.id } } })) as Promise<{ checked: boolean; intact: boolean | null; reason: string | null }>, { success: (r) => (r.intact ? "The file is unchanged" : (r.reason ?? "The file could not be checked")) });
  const href = e.reference_id && EVIDENCE_HREF[e.kind] ? `${EVIDENCE_HREF[e.kind]}${e.reference_id}` : undefined;
  return (
    <li className="rounded-md border bg-base px-3.5 py-3">
      <div className="flex flex-wrap items-center gap-2"><Badge tone={e.file ? "accent" : "neutral"}>{e.file ? "File" : humanise(e.kind)}</Badge><span className="min-w-0 flex-1 truncate text-sm font-medium">{href ? <TextLink href={href}>{e.title}</TextLink> : e.title}</span>
        {e.file && <><Button size="sm" busy={verify.isPending} onClick={() => verify.mutate()}><FileCheck2 />Check</Button><DownloadButton size="sm" path={`/api/v1/${kind}/${c.id}/evidence/${e.id}/download`}>Save</DownloadButton></>}</div>
      {e.description && <p className="mt-1 text-sm text-soft">{e.description}</p>}
      <p className="mt-1.5 flex flex-wrap items-center gap-x-3 text-xs text-dim">{e.file && <span>{e.file.original_filename}, {bytes(e.file.size_bytes)}</span>}<Time at={e.created_at} />{e.sha256 && <CopyText text={e.sha256}>SHA-256 {e.sha256.slice(0, 12)}</CopyText>}</p>
    </li>
  );
}

function Evidence({ c, kind, editable }: { c: Case; kind: Kind; editable: boolean }) {
  const [open, setOpen] = useState(false);
  const refresh = useInvalidate();
  return (
    <Panel title="Evidence" description="Files are stored unchanged with a checksum. They are never opened or run" actions={editable && <Button size="sm" onClick={() => setOpen(true)}><FilePlus2 />Attach a file</Button>}>
      {c.evidence.length === 0 ? <p className="text-sm text-dim">No evidence yet. Reports, explanations, validations and re-analyses have a “Use as evidence” action.</p> : <ul className="space-y-2">{c.evidence.map((e) => <EvidenceRow key={e.id} c={c} kind={kind} e={e} />)}</ul>}
      <Dialog open={open} onOpenChange={setOpen} title="Attach a file">
        <UploadZone path={`/api/v1/${kind}/${c.id}/evidence/files`} accept={[]} title="Drop a file here" action="Attach" fields={[{ name: "title", label: "Title" }, { name: "description", label: "Description" }]} onDone={() => { setOpen(false); void refresh(...REFRESH); }}>Screenshots, logs, tickets or other documents. The server limits the size and type.</UploadZone>
      </Dialog>
    </Panel>
  );
}

function CaseHistory({ c, kind }: { c: Case; kind: Kind }) {
  const q = useGet(at(kind, "/history"), { params: { path: { case_id: c.id }, query: { page_size: 100 } } });
  return <Panel title="History" description="Every change to this case. Entries cannot be edited"><Query query={q}>{(d) => <ol className="space-y-3">{d.items.map((h) => <li key={h.id} className="border-l-2 border-line-strong pl-3"><p className="text-sm">{h.title}</p><p className="text-xs text-dim"><Time at={h.created_at} /> UTC</p></li>)}</ol>}</Query></Panel>;
}

/* ---------------------------------------------------------------- one case */

function CaseDetail({ kind }: { kind: Kind }) {
  const { id } = useParams<{ id: string }>();
  const url = useUrlState();
  const [editing, setEditing] = useState(false);
  const [escalate, setEscalate] = useState(false);
  const q = useGet(at(kind, ""), pathOf(id));
  useCrumb(q.data?.reference);
  return (
    <Query query={q} rows={8}>{(c) => {
      const editable = c.status !== "closed";
      const incident = kind === "incidents";
      const hosts = [...new Set(c.links.flatMap((l) => { const s = l.snapshot as unknown as Snapshot; return [s.ip, s.src_ip, s.dst_ip].filter((x): x is string => Boolean(x)); }))];
      return (
        <>
          <PageHeader title={c.title} meta={<><span className="font-mono text-ink">{c.reference}</span><SeverityTag severity={c.severity} /><StatusTag status={c.status} /><span>Owner: {c.owner ?? "nobody"}</span><span>Opened {time(c.created_at)} UTC</span></>}
            actions={<>{editable && <Button onClick={() => setEditing(true)}><Pencil />Edit</Button>}<StatusChange c={c} kind={kind} /><ReportButton kind={incident ? "incident" : "investigation"} recordId={c.id} />{!incident && c.status !== "closed" && <Button variant="primary" onClick={() => setEscalate(true)}><Siren />Escalate</Button>}</>} />
          {c.resolution && <Notice title={`Resolution${c.resolved_at ? `, ${time(c.resolved_at)} UTC` : ""}`}><p className="whitespace-pre-wrap">{c.resolution}</p></Notice>}
          <Tabs value={url.get("tab") ?? "work"} onChange={(tab) => url.set({ tab, sort: null, order: null })} items={[
            { value: "work", label: "Case file", content: (
              <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-[minmax(0,1fr)_24rem]">
                <div className="space-y-5">{c.description && <Panel title="Description"><p className="whitespace-pre-wrap text-sm text-soft">{c.description}</p></Panel>}<Links c={c} kind={kind} editable={editable} /><Findings c={c} kind={kind} editable={editable} /><Evidence c={c} kind={kind} editable={editable} /></div>
                <div className="space-y-5">
                  {!incident && c.incidents.length > 0 && <Panel title="Incidents"><div className="space-y-2">{c.incidents.map((i) => <CaseLink key={i.id} item={i} />)}</div></Panel>}
                  <Notes c={c} kind={kind} editable={editable} />
                  <Panel title="Hosts in this case">{hosts.length ? <ul className="space-y-1">{hosts.slice(0, 12).map((h) => <li key={h} className="flex items-center justify-between text-sm"><TextLink href={query("/assets", { address: h })} className="font-mono text-xs">{h}</TextLink><Link href={query("/timeline", { address: h })} className="inline-flex items-center gap-1 text-xs text-dim hover:text-accent">Timeline<ArrowRight className="size-3" /></Link></li>)}{hosts.length > 12 && <li className="text-xs text-dim">and {hosts.length - 12} more</li>}</ul> : <p className="text-sm text-dim">No address is linked yet.</p>}</Panel>
                  <Panel title="Dates"><Facts items={[{ label: "Opened", value: <Time at={c.created_at} /> }, { label: "Last change", value: <Time at={c.updated_at} /> }, { label: "Resolved", value: <Time at={c.resolved_at} /> }]} /></Panel>
                </div>
              </div>) },
            { value: "graph", label: "Connections", content: <Explorer kind={incident ? "incident" : "investigation"} id={c.id} /> },
            { value: "timeline", label: "Timeline", content: <TimelineList caseId={c.id} /> },
            { value: "history", label: "History", content: <CaseHistory c={c} kind={kind} /> },
          ]} actions={<Button asChild size="sm" variant="ghost"><Link href={`/${kind}`}>All {kind}</Link></Button>} />
          {editing && <EditDialog c={c} kind={kind} onClose={() => setEditing(false)} />}
          {escalate && <CreateDialog kind="incidents" open onOpenChange={setEscalate} investigations={[c]} />}
        </>
      );
    }}</Query>
  );
}
export const InvestigationDetail = () => <CaseDetail kind="investigations" />;
export const IncidentDetail = () => <CaseDetail kind="incidents" />;
