"use client";

import { Archive, FlaskConical, Plus, Power, PowerOff, RotateCcw, Save, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { PagedTable, Table, type Column } from "@/components/data-table";
import { SeverityTag, StatusTag, Time } from "@/components/domain";
import { FilterBar, FilterSelect, FilterText } from "@/components/filters";
import { query } from "@/components/links";
import { useCrumb } from "@/components/shell/shell";
import { Button } from "@/components/ui/button";
import { Badge, CopyText, Empty, Facts, Loading, Notice, PageHeader, Panel, Query, Tabs } from "@/components/ui/display";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Confirm } from "@/components/ui/overlay";
import { api, problems, unwrap, useAction, useGet, type Schemas } from "@/lib/api";
import { optionsOf, SEVERITIES } from "@/lib/domain";
import { count, humanise, seconds } from "@/lib/format";
import { usePaging, useUrlState } from "@/lib/hooks";
import type { RuleDefinition, RuleFields } from "@/lib/shapes";

import { definitionOf, DefinitionText, RuleBuilder, ruleDraft, type DraftRule } from "./conditions";

type Rule = Schemas["RuleOut"];
type Severity = Schemas["RuleIn"]["severity"];
const definition = (v: { definition: unknown }) => v.definition as RuleDefinition;

export const useRuleFields = () => useGet<"/api/v1/rules/fields", RuleFields>("/api/v1/rules/fields", undefined, { staleTime: Infinity });
export const KIND_TEXT = (k: string) => (k === "flow" ? "Single flow" : "Flows in time");

const STATE_TEXT: Record<string, string> = {
  draft: "A draft is never used for detection. Test it, then enable it.",
  enabled: "The current version runs on every new capture and live session, and its matches create alerts.",
  disabled: "The rule is kept but not used for detection.",
  archived: "The rule is out of use. It can be taken back as disabled.",
};

/* ---------------------------------------------------------------- list */

export function RuleList() {
  const url = useUrlState();
  const paging = usePaging(url, { sort: "updated_at" });
  const list = useGet("/api/v1/rules", { params: { query: { ...paging, kind: url.get("kind") as "flow" | undefined, status: url.get("status") as "draft" | undefined, search: url.get("search") } } });
  const columns: Column<Schemas["RuleSummary"]>[] = [
    { key: "name", header: "Rule", sort: "name", cell: (r) => <span className="block"><span className="font-medium text-ink">{r.name}</span>{r.current.description && <span className="block truncate text-xs text-dim">{r.current.description}</span>}</span> },
    { key: "status", header: "Status", cell: (r) => <StatusTag status={r.status} /> },
    { key: "severity", header: "Severity", cell: (r) => <SeverityTag severity={r.current.severity} /> },
    { key: "kind", header: "Looks at", cell: (r) => KIND_TEXT(r.kind), from: "md" },
    { key: "version", header: "Version", align: "right", cell: (r) => r.current_version, from: "md" },
    { key: "updated", header: "Changed (UTC)", sort: "updated_at", cell: (r) => <Time at={r.updated_at} className="text-xs" />, from: "lg" },
  ];
  return (
    <>
      <PageHeader title="Detection Rules" description="Your own conditions for flows and for groups of flows in time. Every change makes a new version; earlier versions stay."
        actions={<><Button asChild><Link href="/rule-testing"><FlaskConical />Test rules</Link></Button><Button asChild variant="primary"><Link href="/rules/new"><Plus />New rule</Link></Button></>} />
      <Panel title="Rules" flush actions={<FilterBar url={url} keys={["search", "kind", "status"]}>
        <FilterText url={url} name="search" placeholder="Search rules" />
        <FilterSelect url={url} name="kind" all="All kinds" options={[{ value: "flow", label: "Single flow" }, { value: "window", label: "Flows in time" }]} />
        <FilterSelect url={url} name="status" all="All states" options={optionsOf(["draft", "enabled", "disabled", "archived"], humanise)} />
      </FilterBar>}>
        <PagedTable label="Rules" query={list} url={url} paging={paging} columns={columns} rowKey={(r) => r.id} href={(r) => `/rules/${r.id}`} noun="rules"
          empty={url.active(["search", "kind", "status"]) ? <Empty title="No rule matches these filters" /> : <Empty title="No rule yet" action={<Button asChild variant="primary"><Link href="/rules/new"><Plus />Create the first rule</Link></Button>}>The model, the anomaly detector and the built-in checks work without rules. Add rules for what matters in your network.</Empty>} />
      </Panel>
      <BuiltinChecks />
    </>
  );
}

interface Policy { builtin_checks: { name: string; version: number; source: string; title: string; description: string; severity: string }[] }

function BuiltinChecks() {
  const q = useGet<"/api/v1/detections/policy", Policy>("/api/v1/detections/policy");
  return (
    <Panel title="Built-in checks" description="Always active. They are heuristics for behaviour, not signatures of known attacks" flush>
      <Query query={q}>{(p) => <Table label="Built-in checks" rows={p.builtin_checks} rowKey={(c) => c.name} columns={[
        { key: "t", header: "Check", cell: (c) => <span className="text-ink">{c.title}</span> },
        { key: "d", header: "Condition", className: "max-w-none", cell: (c) => <span className="text-xs">{c.description}</span>, from: "md" },
        { key: "s", header: "Severity", cell: (c) => <SeverityTag severity={c.severity} /> },
        { key: "k", header: "Result", cell: (c) => (c.source === "statistic" ? "Information only" : "Alert"), from: "lg" },
      ]} />}</Query>
    </Panel>
  );
}

/* ---------------------------------------------------------------- editor */

function Editor({ info, rule }: { info: RuleFields; rule?: Rule }) {
  const router = useRouter();
  const url = useUrlState();
  const [draft, setDraft] = useState<DraftRule>(() => ruleDraft(rule && definition(rule.current)));
  const [name, setName] = useState(rule?.name ?? "");
  const [severity, setSeverity] = useState<string>(rule?.current.severity ?? "medium");
  const [description, setDescription] = useState(rule?.current.description ?? "");
  const [note, setNote] = useState("");
  const result = definitionOf(draft, info.fields);
  const check = useAction(() => unwrap(api().POST("/api/v1/rules/validate", { body: { definition: result.definition as never } })), { quiet: true });
  const save = useAction(
    () => {
      const body = { name: name.trim(), description, severity: severity as Severity, definition: result.definition as never, change_note: note || null };
      return rule ? unwrap(api().PATCH("/api/v1/rules/{rule_id}", { params: { path: { rule_id: rule.id } }, body })) : unwrap(api().POST("/api/v1/rules", { body }));
    },
    {
      quiet: true, refresh: ["/rules"],
      success: (r) => (!rule ? "Rule created as a draft" : r.current_version === rule.current_version ? "Saved. The condition did not change, so the version stays" : `Saved as version ${r.current_version}`),
      onSuccess: (r) => (rule ? url.set({ tab: null }) : router.push(`/rules/${r.id}`)),
    },
  );
  const error = save.error ?? check.error;
  const change = (d: DraftRule) => { setDraft(d); check.reset(); save.reset(); };
  return (
    <div className="grid grid-cols-1 items-start gap-5 xl:grid-cols-[minmax(0,1fr)_22rem]">
      <Panel title="Condition" description="Only listed fields and comparisons. No code is executed"
        actions={!rule && <><Button size="sm" variant="ghost" onClick={() => change(ruleDraft(info.examples.flow))}>Example: single flow</Button><Button size="sm" variant="ghost" onClick={() => change(ruleDraft(info.examples.window))}>Example: flows in time</Button></>}>
        <RuleBuilder draft={draft} onChange={change} info={info} lockKind={Boolean(rule)} />
      </Panel>
      <div className="space-y-5">
        <Panel title={rule ? "Save as a new version" : "Rule"}>
          <div className="space-y-4">
            <Field label="Name" required>{(p) => <Input {...p} value={name} maxLength={100} onChange={(e) => setName(e.target.value)} />}</Field>
            <Field label="Severity" hint="How urgent a match is">{(p) => <Select {...p} value={severity} onChange={setSeverity} options={optionsOf(SEVERITIES, humanise)} />}</Field>
            <Field label="Description">{(p) => <Textarea {...p} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="What does this find, and what can cause it harmlessly?" />}</Field>
            <Field label="Note about this change">{(p) => <Input {...p} value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />}</Field>
            {result.problem && <p className="text-xs text-dim" role="status">{result.problem}</p>}
            {error && <Notice kind="error" title={error.message}>{problems(error).map((p) => <p key={p}>{p}</p>)}</Notice>}
            {check.data && <Notice>The server accepts this condition.</Notice>}
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" disabled={!name.trim() || !result.definition} busy={save.isPending} onClick={() => save.mutate()}><Save />{rule ? "Save version" : "Save as draft"}</Button>
              <Button disabled={!result.definition} busy={check.isPending} onClick={() => check.mutate()}>Check</Button>
            </div>
          </div>
        </Panel>
        {result.definition && <Panel title="In words"><DefinitionText definition={result.definition} /></Panel>}
      </div>
    </div>
  );
}

export function RuleCreate() {
  const info = useRuleFields();
  useCrumb("New rule");
  return (
    <>
      <PageHeader title="New rule" description="The rule starts as a draft. It does not detect anything until you enable it." />
      <Query query={info}>{(i) => <Editor info={i} />}</Query>
    </>
  );
}

/* ---------------------------------------------------------------- one rule */

function Versions({ rule }: { rule: Rule }) {
  const all = [...rule.versions].sort((a, b) => b.version - a.version);
  const [left, setLeft] = useState(String(all[1]?.version ?? all[0].version));
  const [right, setRight] = useState(String(all[0].version));
  const restore = useAction((version: number) => unwrap(api().POST("/api/v1/rules/{rule_id}/versions/{version}/restore", { params: { path: { rule_id: rule.id, version } } })), { refresh: ["/rules"], success: (r) => `Restored as version ${r.current_version}` });
  const side = (value: string, set: (v: string) => void, label: string) => {
    const v = all.find((x) => String(x.version) === value) ?? all[0];
    return (
      <div className="min-w-0 rounded-lg border bg-base p-4">
        <div className="mb-3 flex items-center gap-3"><Select aria-label={label} className="w-40" value={value} onChange={set} options={all.map((x) => ({ value: String(x.version), label: `Version ${x.version}` }))} /><SeverityTag severity={v.severity} /></div>
        <DefinitionText definition={definition(v)} />
      </div>
    );
  };
  return (
    <div className="space-y-5">
      <Panel title="Versions" flush>
        <Table label="Versions" rows={all} rowKey={(v) => v.id} columns={[
          { key: "v", header: "Version", cell: (v) => <span className="text-ink">Version {v.version}{v.version === rule.current_version && <Badge tone="accent" className="ml-2">Current</Badge>}</span> },
          { key: "n", header: "Note", cell: (v) => v.change_note ?? "–" }, { key: "s", header: "Severity", cell: (v) => <SeverityTag severity={v.severity} /> },
          { key: "a", header: "Saved (UTC)", cell: (v) => <Time at={v.created_at} className="text-xs" />, from: "md" },
          { key: "r", header: <span className="sr-only">Actions</span>, align: "right", cell: (v) => v.version !== rule.current_version && rule.status !== "archived" && <Button size="sm" busy={restore.isPending && restore.variables === v.version} onClick={() => restore.mutate(v.version)}><RotateCcw />Restore</Button> },
        ]} />
      </Panel>
      {all.length > 1 && (
        <Panel title="Compare two versions" actions={left !== right && <Button asChild size="sm"><Link href={query("/rule-testing", { rules: `${rule.id}@${left},${rule.id}@${right}` })}><FlaskConical />Test both on traffic</Link></Button>}>
          <div className="grid gap-4 lg:grid-cols-2">{side(left, setLeft, "First version")}{side(right, setRight, "Second version")}</div>
        </Panel>
      )}
    </div>
  );
}

function Executions({ id }: { id: string }) {
  const url = useUrlState();
  const paging = usePaging(url, { sort: "created_at" });
  const list = useGet("/api/v1/rules/{rule_id}/executions", { params: { path: { rule_id: id }, query: paging } });
  return (
    <Panel title="When the rule was evaluated" description="Detection on captures and sessions, and dry runs" flush>
      <PagedTable label="Evaluations" query={list} url={url} paging={paging} rowKey={(e) => e.id} noun="evaluations" empty={<Empty title="The rule has not been evaluated yet" />} columns={[
        { key: "at", header: "Time (UTC)", cell: (e) => <Time at={e.created_at} className="text-xs" /> }, { key: "m", header: "Matches", align: "right", cell: (e) => <span className="text-ink">{count(e.matches)}</span> },
        { key: "f", header: "Flows evaluated", align: "right", cell: (e) => count(e.flows_evaluated) }, { key: "u", header: "Undetermined", align: "right", cell: (e) => count(e.undetermined), from: "md" }, { key: "s", header: "Time needed", align: "right", cell: (e) => seconds(e.seconds), from: "md" },
      ]} />
    </Panel>
  );
}

function RuleHistory({ id }: { id: string }) {
  const q = useGet("/api/v1/rules/{rule_id}/history", { params: { path: { rule_id: id }, query: { page_size: 50 } } });
  return <Panel title="History"><Query query={q}>{(d) => <ol className="space-y-3">{d.items.map((h) => <li key={h.id} className="border-l-2 border-line-strong pl-3"><p className="text-sm">{h.title}</p><p className="text-xs text-dim"><Time at={h.created_at} /> UTC</p></li>)}</ol>}</Query></Panel>;
}

export function RuleDetail() {
  const { id } = useParams<{ id: string }>();
  const url = useUrlState();
  const router = useRouter();
  const path = { params: { path: { rule_id: id } } };
  const info = useRuleFields();
  const q = useGet("/api/v1/rules/{rule_id}", path);
  const set = useAction((status: "enabled" | "disabled" | "archived") => unwrap(api().POST("/api/v1/rules/{rule_id}/status", { ...path, body: { status } })), { refresh: ["/rules"], success: (r) => `The rule is now ${r.status}` });
  const remove = useAction(() => api().DELETE("/api/v1/rules/{rule_id}", path), { success: "Rule deleted", onSuccess: () => router.push("/rules") });
  useCrumb(q.data?.name);
  return (
    <Query query={q} rows={8}>{(r) => {
      const allowed = info.data?.transitions[r.status] ?? [];
      return (
        <>
          <PageHeader title={r.name} description={r.current.description || undefined}
            meta={<><StatusTag status={r.status} /><SeverityTag severity={r.current.severity} /><span>{KIND_TEXT(r.kind)}</span><span>Version {r.current_version}</span><CopyText text={r.current.content_hash}>{r.current.content_hash.slice(0, 12)}</CopyText></>}
            actions={<>
              <Button asChild><Link href={query("/rule-testing", { rules: r.id })}><FlaskConical />Test</Link></Button>
              <Button asChild><Link href={query("/alerts", { rule: r.id })}>Alerts</Link></Button>
              {allowed.includes("enabled") && <Confirm trigger={<Button variant="primary" busy={set.isPending}><Power />Enable</Button>} title="Enable this rule?" action="Enable rule" danger={false} onConfirm={() => set.mutate("enabled")}>Version {r.current_version} will run on every new capture and live session, and its matches will create alerts. Earlier traffic is not evaluated again.</Confirm>}
              {allowed.includes("disabled") && <Button busy={set.isPending} onClick={() => set.mutate("disabled")}><PowerOff />{r.status === "archived" ? "Take back" : "Disable"}</Button>}
              {allowed.includes("archived") && <Button size="icon" aria-label="Archive the rule" title="Archive" onClick={() => set.mutate("archived")}><Archive /></Button>}
              {r.status !== "enabled" && <Confirm trigger={<Button size="icon" variant="danger" aria-label="Delete the rule"><Trash2 /></Button>} title="Delete this rule?" action="Delete rule" onConfirm={() => remove.mutate()}>The server refuses when detections, alerts or validation runs depend on the rule. Archive it then, so that they stay explainable.</Confirm>}
            </>} />
          <Notice>{STATE_TEXT[r.status]}</Notice>
          <Tabs value={url.get("tab") ?? "definition"} onChange={(tab) => url.set({ tab, sort: null, order: null })} items={[
            { value: "definition", label: "Condition", content: (
              <div className="grid items-start gap-5 xl:grid-cols-2">
                <Panel title="Condition"><DefinitionText definition={definition(r.current)} /></Panel>
                <Panel title="Details"><Facts items={[{ label: "Current version", value: r.current_version }, { label: "Saved", value: <Time at={r.current.created_at} /> }, { label: "Created", value: <Time at={r.created_at} /> }, { label: "Note", value: r.current.change_note ?? "–" }]} /></Panel>
              </div>) },
            { value: "edit", label: "Edit", hidden: r.status === "archived", content: info.data ? <Editor key={r.current.id} info={info.data} rule={r} /> : <Loading rows={6} /> },
            { value: "versions", label: "Versions", count: r.versions.length, content: <Versions key={r.current.id} rule={r} /> },
            { value: "executions", label: "Evaluations", content: <Executions id={r.id} /> },
            { value: "history", label: "History", content: <RuleHistory id={r.id} /> },
          ]} />
        </>
      );
    }}</Query>
  );
}
