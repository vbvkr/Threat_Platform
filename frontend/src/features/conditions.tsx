"use client";

import { ChevronsUpDown, FolderPlus, Plus, Trash2 } from "lucide-react";
import { useMemo, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Checkbox, Field, Input, SearchInput, Select } from "@/components/ui/form";
import { Popover } from "@/components/ui/overlay";
import { number, seconds } from "@/lib/format";
import type { Condition, FieldInfo, Leaf, RuleDefinition, RuleFields, WindowCondition } from "@/lib/shapes";
import { cn } from "@/lib/utils";

/* ---------------------------------------------------------------- reading */

export const OPERATOR_SIGN: Record<string, string> = { eq: "=", ne: "≠", gt: ">", gte: "≥", lt: "<", lte: "≤", between: "between", in: "one of", not_in: "none of", contains: "contains", in_subnet: "in network", not_in_subnet: "outside network", is_missing: "is missing", is_present: "is available" };
const noValue = (op: string) => op === "is_missing" || op === "is_present";
const isList = (op: string) => op === "in" || op === "not_in" || op === "between";
const FIELD_WORDS: Record<string, string> = { src: "source", dst: "destination", ip: "IP", fwd: "forward", bwd: "backward", tcp: "TCP", id: "ID", mac: "MAC" };
export const fieldLabel = (f: string) => (f.startsWith("feature:") ? f.slice(8) : f.startsWith("tcp_flag:") ? `${f.slice(9)} flags` : f.split("_").map((w) => FIELD_WORDS[w] ?? w).join(" "));

function valueText(leaf: Leaf) {
  if (noValue(leaf.op)) return "";
  if (Array.isArray(leaf.value)) return leaf.op === "between" ? `${leaf.value[0]} and ${leaf.value[1]}` : leaf.value.join(", ");
  return String(leaf.value);
}

/** A condition as readable text with its structure. */
export function ConditionText({ condition, depth = 0 }: { condition: Condition; depth?: number }) {
  if ("field" in condition) return <span className="inline"><span className="text-ink">{fieldLabel(condition.field)}</span> <span className="text-accent">{OPERATOR_SIGN[condition.op] ?? condition.op}</span> <span className="break-words font-mono text-xs text-ink">{valueText(condition)}</span></span>;
  if ("not" in condition) return <span><span className="text-medium">not</span> (<ConditionText condition={condition.not} depth={depth + 1} />)</span>;
  const all = "all" in condition;
  const items = all ? condition.all : condition.any;
  if (items.length === 1) return <ConditionText condition={items[0]} depth={depth} />;
  return (
    <span className={cn("block", depth > 0 && "my-1 border-l-2 border-line-strong pl-3")}>
      <span className="text-dim">{all ? "All of" : "Any of"}</span>
      {items.map((c, i) => <span key={i} className="block py-0.5"><ConditionText condition={c} depth={depth + 1} /></span>)}
    </span>
  );
}

const metricText = (c: WindowCondition) => (c.metric === "count" ? "number of flows" : c.metric === "distinct" ? `different ${fieldLabel(c.field ?? "")} values` : `sum of ${fieldLabel(c.field ?? "")}`);

export function DefinitionText({ definition: d }: { definition: RuleDefinition }) {
  if (d.kind === "flow") return <div className="text-sm text-soft"><p className="mb-1 text-xs text-dim">A flow matches when</p><ConditionText condition={d.match} /></div>;
  return (
    <div className="space-y-2.5 text-sm text-soft">
      <div><p className="text-xs text-dim">Counted flows</p>{d.filter ? <ConditionText condition={d.filter} /> : "All flows"}</div>
      <div><p className="text-xs text-dim">Grouped by</p>{d.group_by.map(fieldLabel).join(" and ")}, in windows of {seconds(d.window_seconds)}{d.step_seconds ? ` every ${seconds(d.step_seconds)}` : ""}</div>
      <div><p className="text-xs text-dim">A window matches when</p>{d.conditions.map((c, i) => <p key={i}>{i > 0 && "and "}{metricText(c)} <span className="text-accent">{OPERATOR_SIGN[c.op] ?? c.op}</span> <span className="font-mono text-xs text-ink">{number(c.value, 8)}</span></p>)}</div>
    </div>
  );
}

/* ---------------------------------------------------------------- editing */

interface DraftLeaf { id: number; field: string; op: string; text: string; second: string }
export interface DraftGroup { id: number; mode: "all" | "any" | "none"; items: (DraftLeaf | DraftGroup)[] }

let next = 1;
const isGroup = (x: DraftLeaf | DraftGroup): x is DraftGroup => "mode" in x;
export const emptyGroup = (mode: DraftGroup["mode"] = "all"): DraftGroup => ({ id: next++, mode, items: [] });
const newLeaf = (field?: FieldInfo): DraftLeaf => ({ id: next++, field: field?.field ?? "", op: field?.operators[0] ?? "eq", text: field?.type === "bool" ? "true" : "", second: "" });

/** A stored condition as an editable draft. Every condition of the language can be shown, so nothing is lost. */
export function draftOf(condition: Condition | null | undefined): DraftGroup {
  if (!condition) return emptyGroup();
  const item = (c: Condition): DraftLeaf | DraftGroup => {
    if ("field" in c) {
      const list = Array.isArray(c.value) ? c.value.map(String) : [];
      return { id: next++, field: c.field, op: c.op, text: c.op === "between" ? (list[0] ?? "") : list.length ? list.join(", ") : c.value == null ? "" : String(c.value), second: c.op === "between" ? (list[1] ?? "") : "" };
    }
    if ("not" in c) return { id: next++, mode: "none", items: ("any" in c.not ? c.not.any : [c.not]).map(item) };
    return { id: next++, mode: "all" in c ? "all" : "any", items: ("all" in c ? c.all : c.any).map(item) };
  };
  const root = item(condition);
  return isGroup(root) ? root : { id: next++, mode: "all", items: [root] };
}

/** The condition that the API receives, or the first thing that is still missing. */
export function conditionOf(group: DraftGroup, fields: FieldInfo[]): { condition: Condition | null; problem?: string } {
  const types = new Map(fields.map((f) => [f.field, f.type]));
  let problem: string | undefined;
  const scalar = (text: string, type: string | undefined, field: string) => {
    const t = text.trim();
    if (!t) problem ??= `${fieldLabel(field)} needs a value.`;
    if (type === "number") { const n = Number(t); if (t && !Number.isFinite(n)) problem ??= `${fieldLabel(field)} needs a number.`; return n; }
    if (type === "bool") return t === "true";
    if (type === "time" && t && !/(Z|[+-]\d\d:\d\d)$/.test(t)) { const at = new Date(`${t}Z`); return Number.isNaN(at.getTime()) ? t : at.toISOString(); }
    return t;
  };
  const build = (x: DraftLeaf | DraftGroup): Condition => {
    if (isGroup(x)) {
      if (!x.items.length) problem ??= "A group of conditions is empty.";
      const items = x.items.map(build);
      if (x.mode === "none") return { not: items.length === 1 ? items[0] : { any: items } };
      return x.mode === "all" ? { all: items } : { any: items };
    }
    if (!x.field) { problem ??= "Choose a field for every condition."; return { field: "", op: x.op }; }
    if (noValue(x.op)) return { field: x.field, op: x.op };
    const type = types.get(x.field);
    const subnet = x.op.endsWith("subnet");
    if (x.op === "between") return { field: x.field, op: x.op, value: [scalar(x.text, type, x.field), scalar(x.second, type, x.field)] };
    if (isList(x.op)) { const parts = x.text.split(",").map((p) => p.trim()).filter(Boolean); if (!parts.length) problem ??= `${fieldLabel(x.field)} needs at least one value.`; return { field: x.field, op: x.op, value: parts.map((p) => scalar(p, type, x.field)) }; }
    return { field: x.field, op: x.op, value: scalar(x.text, subnet ? "text" : type, x.field) };
  };
  if (!group.items.length) return { condition: null };
  const condition = group.items.length === 1 && group.mode !== "none" ? build(group.items[0]) : build(group);
  return { condition, problem };
}

const KIND = (f: string) => (f.startsWith("feature:") ? "Model features" : f.startsWith("tcp_flag:") ? "TCP flags" : "Basic fields");

/** Searchable, because the API offers dozens of fields. */
export function FieldPicker({ value, onChange, fields, label = "Field", className }: { value: string; onChange: (f: FieldInfo) => void; fields: FieldInfo[]; label?: string; className?: string }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const list = useRef<HTMLUListElement>(null);
  const found = fields.filter((f) => `${f.field} ${fieldLabel(f.field)} ${f.description}`.toLowerCase().includes(text.toLowerCase()));
  const pick = (f: FieldInfo) => { onChange(f); setOpen(false); };
  const move = (e: React.KeyboardEvent) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    const all = [...(list.current?.querySelectorAll("button") ?? [])];
    const at = all.indexOf(document.activeElement as HTMLButtonElement);
    all[Math.max(0, Math.min(all.length - 1, at + (e.key === "ArrowDown" ? 1 : -1)))]?.focus();
  };
  return (
    <Popover open={open} onOpenChange={(o) => { setOpen(o); setText(""); }} align="start" className="w-84 p-0"
      trigger={<button type="button" aria-label={value ? `${label}: ${fieldLabel(value)}` : label} className={cn("flex h-8 w-full items-center justify-between gap-2 rounded-md border border-line-strong bg-base px-2.5 text-left text-sm hover:border-[#3a4a54] focus-visible:border-accent", className)}><span className={cn("truncate", !value && "text-dim")}>{value ? fieldLabel(value) : "Choose a field"}</span><ChevronsUpDown className="size-3.5 shrink-0 text-dim" /></button>}>
      <div onKeyDown={move}>
        <div className="border-b p-2"><SearchInput aria-label="Find a field" placeholder="Find a field" value={text} onChange={setText} autoFocus onKeyDown={(e) => { if (e.key === "Enter" && found[0]) { e.preventDefault(); pick(found[0]); } }} /></div>
        <ul ref={list} className="max-h-72 overflow-y-auto p-1">
          {found.length === 0 && <li className="px-2 py-3 text-center text-xs text-dim">No field with this name</li>}
          {found.map((f, i) => (
            <li key={f.field}>
              {(i === 0 || KIND(found[i - 1].field) !== KIND(f.field)) && <p className="px-2 pb-1 pt-2 text-2xs font-medium text-dim">{KIND(f.field)}</p>}
              <button type="button" onClick={() => pick(f)} className={cn("block w-full rounded-sm px-2 py-1.5 text-left hover:bg-hover focus-visible:bg-hover", f.field === value && "bg-accent/10")}><span className="block text-sm text-ink">{fieldLabel(f.field)}</span><span className="block text-xs text-dim">{f.description}</span></button>
            </li>
          ))}
        </ul>
      </div>
    </Popover>
  );
}

function LeafRow({ leaf, fields, operators, onChange, onRemove }: { leaf: DraftLeaf; fields: FieldInfo[]; operators: Record<string, string>; onChange: (l: DraftLeaf) => void; onRemove: () => void }) {
  const info = fields.find((f) => f.field === leaf.field);
  const numeric = info?.type === "number" && !isList(leaf.op);
  const type = info?.type === "time" ? "datetime-local" : "text";
  const shown = (v: string) => (type === "datetime-local" && v.endsWith("Z") ? v.slice(0, 16) : v);
  return (
    <div className="grid gap-2 rounded-md border bg-card p-2 sm:grid-cols-[minmax(9rem,1.2fr)_minmax(8rem,0.9fr)_minmax(9rem,1.4fr)_auto]">
      <FieldPicker value={leaf.field} fields={fields} onChange={(f) => onChange({ ...leaf, field: f.field, op: f.operators.includes(leaf.op) ? leaf.op : f.operators[0], text: f.type === "bool" ? "true" : info?.type === f.type ? leaf.text : "", second: "" })} />
      <Select aria-label="Comparison" value={leaf.op} onChange={(op) => onChange({ ...leaf, op })} options={(info?.operators ?? ["eq"]).map((o) => ({ value: o, label: OPERATOR_SIGN[o] && OPERATOR_SIGN[o].length <= 2 ? `${OPERATOR_SIGN[o]}  ${operators[o] ?? ""}` : (OPERATOR_SIGN[o] ?? o), hint: OPERATOR_SIGN[o]?.length > 2 ? operators[o] : undefined }))} />
      {noValue(leaf.op) ? <span className="hidden self-center text-xs text-dim sm:block">No value needed</span>
        : info?.type === "bool" ? <Select aria-label="Value" value={leaf.text} onChange={(text) => onChange({ ...leaf, text })} options={[{ value: "true", label: "Yes" }, { value: "false", label: "No" }]} />
        : leaf.op === "between" ? <span className="flex items-center gap-2"><Input aria-label="From" type={type} inputMode={numeric ? "decimal" : undefined} value={shown(leaf.text)} onChange={(e) => onChange({ ...leaf, text: e.target.value })} /><span className="text-xs text-dim">and</span><Input aria-label="To" type={type} inputMode="decimal" value={shown(leaf.second)} onChange={(e) => onChange({ ...leaf, second: e.target.value })} /></span>
        : <Input aria-label="Value" type={type} className="font-mono text-xs" inputMode={numeric ? "decimal" : undefined} value={shown(leaf.text)} onChange={(e) => onChange({ ...leaf, text: e.target.value })} placeholder={leaf.op.endsWith("subnet") ? "10.0.0.0/8" : isList(leaf.op) ? "Values, separated by commas" : info?.type === "ip" ? "10.0.0.5" : info?.type === "number" ? "Number" : "Text"} />}
      <Button variant="ghost" size="icon" aria-label="Remove the condition" onClick={onRemove}><Trash2 /></Button>
    </div>
  );
}

/** Builds a condition from fields and comparisons that the API allows. There is no free text that could run as code. */
export function ConditionBuilder({ group, onChange, fields, operators, depth = 0, onRemove, emptyText = "No condition: everything matches." }: { group: DraftGroup; onChange: (g: DraftGroup) => void; fields: FieldInfo[]; operators: Record<string, string>; depth?: number; onRemove?: () => void; emptyText?: string }) {
  const change = (i: number, x: DraftLeaf | DraftGroup | null) => onChange({ ...group, items: x ? group.items.map((y, j) => (j === i ? x : y)) : group.items.filter((_, j) => j !== i) });
  return (
    <div className={cn("rounded-lg border bg-base p-3", depth > 0 && "border-line-strong")}>
      <div className="mb-2.5 flex flex-wrap items-center gap-2 text-xs text-dim">
        <span>Match</span>
        <Select aria-label="How the conditions are combined" className="h-7 w-24 text-xs" value={group.mode} onChange={(mode) => onChange({ ...group, mode: mode as "all" })} options={[{ value: "all", label: "all" }, { value: "any", label: "any" }, { value: "none", label: "none" }]} />
        <span>of these conditions</span>
        <span className="ml-auto flex gap-1">
          <Button size="sm" variant="ghost" onClick={() => onChange({ ...group, items: [...group.items, newLeaf()] })}><Plus />Condition</Button>
          {depth < 3 && <Button size="sm" variant="ghost" onClick={() => onChange({ ...group, items: [...group.items, { ...emptyGroup("any"), items: [newLeaf()] }] })}><FolderPlus />Group</Button>}
          {onRemove && <Button size="icon-sm" variant="ghost" aria-label="Remove the group" onClick={onRemove}><Trash2 /></Button>}
        </span>
      </div>
      <div className="space-y-2">
        {group.items.length === 0 && <p className="px-1 py-2 text-sm text-dim">{emptyText}</p>}
        {group.items.map((x, i) => isGroup(x)
          ? <ConditionBuilder key={x.id} group={x} depth={depth + 1} fields={fields} operators={operators} onChange={(g) => change(i, g)} onRemove={() => change(i, null)} emptyText="Add a condition or remove this group." />
          : <LeafRow key={x.id} leaf={x} fields={fields} operators={operators} onChange={(l) => change(i, l)} onRemove={() => change(i, null)} />)}
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- whole rules */

export interface DraftRule { kind: "flow" | "window"; match: DraftGroup; groupBy: string[]; window: string; step: string; conditions: { metric: string; field: string; op: string; value: string }[] }

export function ruleDraft(d?: RuleDefinition): DraftRule {
  return {
    kind: d?.kind ?? "flow",
    match: draftOf(d ? (d.kind === "flow" ? d.match : d.filter) : null),
    groupBy: d?.kind === "window" ? d.group_by : ["src_ip", "dst_ip"],
    window: d?.kind === "window" ? String(d.window_seconds) : "60",
    step: d?.kind === "window" && d.step_seconds ? String(d.step_seconds) : "",
    conditions: d?.kind === "window" ? d.conditions.map((c) => ({ metric: c.metric, field: c.field ?? "", op: c.op, value: String(c.value) })) : [{ metric: "count", field: "", op: "gte", value: "20" }],
  };
}

export function definitionOf(draft: DraftRule, fields: FieldInfo[]): { definition?: RuleDefinition; problem?: string } {
  const { condition, problem } = conditionOf(draft.match, fields);
  if (problem) return { problem };
  if (draft.kind === "flow") return condition ? { definition: { kind: "flow", match: condition } } : { problem: "A flow rule needs at least one condition." };
  if (!draft.groupBy.length) return { problem: "Choose what flows are grouped by." };
  const whole = (t: string) => /^\d+$/.test(t.trim()) && Number(t) > 0;
  if (!whole(draft.window)) return { problem: "The window needs a length in whole seconds." };
  if (draft.step && !whole(draft.step)) return { problem: "The step needs a length in whole seconds." };
  for (const c of draft.conditions) {
    if (!(Number(c.value) > 0)) return { problem: "Every threshold needs a number above zero." };
    if (c.metric !== "count" && !c.field) return { problem: "Choose the field of every measurement." };
  }
  return { definition: { kind: "window", filter: condition, group_by: draft.groupBy, window_seconds: Number(draft.window), step_seconds: draft.step ? Number(draft.step) : null, conditions: draft.conditions.map((c) => ({ metric: c.metric, ...(c.metric === "count" ? {} : { field: c.field }), op: c.op, value: Number(c.value) })) } };
}

const METRICS = [{ value: "count", label: "Number of flows" }, { value: "distinct", label: "Different values of" }, { value: "sum", label: "Sum of" }];

export function RuleBuilder({ draft, onChange, info, lockKind }: { draft: DraftRule; onChange: (d: DraftRule) => void; info: RuleFields; lockKind?: boolean }) {
  const summable = useMemo(() => info.fields.filter((f) => f.type === "number" && !f.field.endsWith("_port")), [info]);
  const distinct = useMemo(() => info.window.distinct_fields.map((f) => info.fields.find((x) => x.field === f) ?? { field: f, type: "text", operators: [], description: "" }), [info]);
  const toggle = (key: string, on: boolean) => {
    const clash = key === "host" ? ["src_ip", "dst_ip"] : key.endsWith("_ip") ? ["host"] : [];
    onChange({ ...draft, groupBy: on ? [...draft.groupBy.filter((g) => !clash.includes(g)), key] : draft.groupBy.filter((g) => g !== key) });
  };
  const measure = (i: number, part: Partial<DraftRule["conditions"][number]>) => onChange({ ...draft, conditions: draft.conditions.map((c, j) => (j === i ? { ...c, ...part } : c)) });
  return (
    <div className="space-y-5">
      {!lockKind && (
        <div role="radiogroup" aria-label="Kind of rule" className="grid gap-2 sm:grid-cols-2">
          {([["flow", "Single flow", "Looks at each flow on its own, for example a port or a size."], ["window", "Group of flows in time", "Counts related flows, for example 20 connections from one host in a minute."]] as const).map(([k, title, text]) => (
            <button key={k} type="button" role="radio" aria-checked={draft.kind === k} onClick={() => onChange({ ...draft, kind: k })} className="rounded-lg border bg-base px-3.5 py-3 text-left hover:border-line-strong aria-checked:border-accent/60 aria-checked:bg-accent/[0.06]"><span className="block text-sm font-medium">{title}</span><span className="block text-xs text-dim">{text}</span></button>
          ))}
        </div>
      )}
      <div><p className="mb-1.5 text-xs font-medium text-soft">{draft.kind === "flow" ? "A flow matches when" : "Count only flows where"}</p>
        <ConditionBuilder group={draft.match} onChange={(match) => onChange({ ...draft, match })} fields={info.fields} operators={info.operators} emptyText={draft.kind === "flow" ? "Add the first condition." : "No condition: all flows are counted."} /></div>
      {draft.kind === "window" && (
        <>
          <fieldset><legend className="mb-1.5 text-xs font-medium text-soft">Group flows by</legend>
            <div className="flex flex-wrap gap-x-5 gap-y-2">{info.window.group_by.map((k) => <label key={k} className="flex cursor-pointer items-center gap-2 text-sm"><Checkbox checked={draft.groupBy.includes(k)} onCheckedChange={(on) => toggle(k, on === true)} />{k === "host" ? "host (either side)" : fieldLabel(k)}</label>)}</div></fieldset>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Window length in seconds" required>{(p) => <Input {...p} inputMode="numeric" value={draft.window} onChange={(e) => onChange({ ...draft, window: e.target.value })} />}</Field>
            <Field label="Step in seconds" hint="Empty: windows follow one another. A smaller step overlaps them.">{(p) => <Input {...p} inputMode="numeric" value={draft.step} placeholder="Same as the window" onChange={(e) => onChange({ ...draft, step: e.target.value })} />}</Field>
          </div>
          <div><p className="mb-1.5 text-xs font-medium text-soft">A window matches when all of these hold</p>
            <div className="space-y-2 rounded-lg border bg-base p-3">
              {draft.conditions.map((c, i) => (
                <div key={i} className="grid gap-2 rounded-md border bg-card p-2 sm:grid-cols-[minmax(9rem,1fr)_minmax(9rem,1fr)_5rem_minmax(6rem,0.7fr)_auto]">
                  <Select aria-label="Measurement" value={c.metric} onChange={(metric) => measure(i, { metric, field: "" })} options={METRICS} />
                  {c.metric === "count" ? <span className="hidden sm:block" /> : <FieldPicker value={c.field} fields={c.metric === "distinct" ? distinct : summable} onChange={(f) => measure(i, { field: f.field })} />}
                  <Select aria-label="Comparison" value={c.op} onChange={(op) => measure(i, { op })} options={[{ value: "gte", label: "≥" }, { value: "gt", label: ">" }]} />
                  <Input aria-label="Threshold" inputMode="decimal" value={c.value} onChange={(e) => measure(i, { value: e.target.value })} />
                  <Button variant="ghost" size="icon" aria-label="Remove the measurement" disabled={draft.conditions.length === 1} onClick={() => onChange({ ...draft, conditions: draft.conditions.filter((_, j) => j !== i) })}><Trash2 /></Button>
                </div>
              ))}
              {draft.conditions.length < 4 && <Button size="sm" variant="ghost" onClick={() => onChange({ ...draft, conditions: [...draft.conditions, { metric: "distinct", field: "dst_port", op: "gte", value: "10" }] })}><Plus />Measurement</Button>}
            </div></div>
        </>
      )}
      <p className="text-xs text-dim">{info.missing_values}</p>
    </div>
  );
}

