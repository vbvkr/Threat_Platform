"use client";

import { ArrowUpFromLine, Download, FileText, FolderPlus, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type DragEvent, type ReactNode } from "react";
import { toast } from "sonner";

import { SeverityTag } from "@/components/domain";
import { Button, type ButtonProps } from "@/components/ui/button";
import { Notice, Progress, Segmented } from "@/components/ui/display";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Dialog, Menu, Tip } from "@/components/ui/overlay";
import { api, ApiError, download, unwrap, upload, useAction, useGet, type Schemas, type UploadState } from "@/lib/api";
import { optionsOf, SEVERITIES } from "@/lib/domain";
import { bytes, humanise, percent } from "@/lib/format";
import { isActive, useJob } from "@/lib/hooks";
import { cn } from "@/lib/utils";

/* ---------------------------------------------------------------- uploads */

interface UploadProps<R> {
  path: string;
  accept: string[];
  title: string;
  children?: ReactNode;
  /** Text field names and labels that travel with the file. */
  fields?: { name: string; label: string; placeholder?: string }[];
  onDone: (result: R) => void;
  action?: string;
}

/** Real upload: the percentage is what the browser has sent, and cancelling stops the transfer. */
export function UploadZone<R>({ path, accept, title, children, fields = [], onDone, action = "Upload and analyse" }: UploadProps<R>) {
  const [file, setFile] = useState<File>();
  const [over, setOver] = useState(false);
  const [state, setState] = useState<UploadState>();
  const [error, setError] = useState<ApiError>();
  const [values, setValues] = useState<Record<string, string>>({});
  const input = useRef<HTMLInputElement>(null);
  const abort = useRef<AbortController>(null);

  const choose = (f: File | undefined) => {
    setError(undefined);
    if (!f) return;
    if (accept.length && !accept.some((e) => f.name.toLowerCase().endsWith(e))) return setError(new ApiError(`${f.name} is not one of the accepted types: ${accept.join(", ")}.`, "type", 0));
    setFile(f);
  };
  const drop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    if (!state) choose(e.dataTransfer.files[0]);
  };
  const send = async () => {
    if (!file) return;
    abort.current = new AbortController();
    setError(undefined);
    setState({ loaded: 0, total: file.size });
    try {
      const result = await upload<R>(path, { file, ...values }, setState, abort.current.signal);
      setFile(undefined);
      setValues({});
      onDone(result);
    } catch (e) {
      if (e instanceof ApiError && e.code !== "cancelled") setError(e);
    }
    setState(undefined);
  };
  const known = (error?.code === "duplicate_file" ? error.details : undefined) as { dataset_id?: string; capture_id?: string } | undefined;
  const existing = known?.capture_id ? `/captures/${known.capture_id}` : known?.dataset_id ? `/datasets/${known.dataset_id}` : undefined;
  const share = state ? (state.loaded / Math.max(state.total, 1)) * 100 : 0;

  return (
    <div className="space-y-3">
      <div onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}
        className={cn("rounded-lg border border-dashed border-line-strong bg-base px-5 py-6 transition-colors", over && "border-accent bg-accent/[0.06]")}>
        {file ? (
          <div>
            <div className="flex items-center gap-3">
              <FileText className="size-5 shrink-0 text-accent" aria-hidden />
              <div className="min-w-0 flex-1"><p className="truncate text-sm font-medium">{file.name}</p><p className="text-xs text-dim num">{state ? `${bytes(state.loaded)} of ${bytes(state.total)} sent` : bytes(file.size)}</p></div>
              {state ? <Button size="sm" onClick={() => abort.current?.abort()}>Cancel upload</Button> : <Button size="icon-sm" variant="ghost" aria-label="Remove the file" onClick={() => setFile(undefined)}><X /></Button>}
            </div>
            {state && <><Progress value={share} label="Upload" className="mt-3" /><p className="mt-1.5 text-xs text-dim">{share >= 100 ? "Sent. The server is checking the file." : `${share.toFixed(0)}% sent`}</p></>}
          </div>
        ) : (
          <div className="flex flex-col items-center gap-1.5 text-center">
            <ArrowUpFromLine className="mb-1 size-5 text-dim" aria-hidden />
            <p className="text-sm text-ink">{title}</p>
            {children && <div className="max-w-lg text-xs text-dim">{children}</div>}
            <Button size="sm" className="mt-2.5" onClick={() => input.current?.click()}>Choose a file</Button>
          </div>
        )}
        <input ref={input} type="file" accept={accept.join(",")} className="sr-only" tabIndex={-1} aria-label={title} onChange={(e) => { choose(e.target.files?.[0]); e.target.value = ""; }} />
      </div>
      {error && <Notice kind="error" title={error.message}>{existing && <Link href={existing}>Open the stored record</Link>}</Notice>}
      {file && !state && (
        <div className="flex flex-wrap items-end gap-3">
          {fields.map((f) => <Field key={f.name} label={f.label} className="min-w-52 flex-1">{(p) => <Input {...p} value={values[f.name] ?? ""} placeholder={f.placeholder} maxLength={200} onChange={(e) => setValues({ ...values, [f.name]: e.target.value })} />}</Field>)}
          <Button variant="primary" onClick={send}><ArrowUpFromLine />{action}</Button>
        </div>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- jobs */

/** Progress of one background job, with cancellation and the reason of a failure. */
export function JobStatus({ id, title, onEnd }: { id: string | null | undefined; title?: string; onEnd?: () => void }) {
  const job = useJob(id);
  const ended = useRef<string>(null);
  const cancel = useAction(() => api().POST("/api/v1/jobs/{job_id}/cancel", { params: { path: { job_id: id! } } }), { refresh: ["/jobs"], success: "Cancellation requested" });
  const j = job.data;
  const over = j && !isActive(j.status);
  useEffect(() => {
    if (!over || !id || ended.current === id) return;
    ended.current = id;
    onEnd?.();
  }, [over, id, onEnd]);
  if (!id || !j) return null;
  if (over) {
    if (j.status === "completed") return null;
    return <Notice kind={j.status === "failed" ? "error" : "warn"} title={j.status === "failed" ? `${title ?? humanise(j.type)} failed` : `${title ?? humanise(j.type)} was cancelled`}>{j.error_message}</Notice>;
  }
  return (
    <div className="rounded-lg border border-accent/30 bg-accent/[0.05] px-4 py-3" role="status">
      <div className="flex items-center justify-between gap-4 text-sm">
        <span className="min-w-0 truncate"><span className="font-medium">{title ?? humanise(j.type)}</span><span className="ml-2 text-dim">{j.progress_message ?? (j.status === "pending" ? "Waiting. One job runs at a time." : "Starting")}</span></span>
        <span className="flex shrink-0 items-center gap-3 text-xs text-dim num">{j.progress_percent != null && percent(j.progress_percent / 100, 0)}<Button size="sm" busy={cancel.isPending} disabled={j.cancel_requested} onClick={() => cancel.mutate()}>{j.cancel_requested ? "Cancelling" : "Cancel"}</Button></span>
      </div>
      <Progress value={j.progress_percent} label={title ?? humanise(j.type)} className="mt-2.5" />
    </div>
  );
}

/* ---------------------------------------------------------------- downloads and reports */

export function DownloadButton({ path, body, children = "Download", ...props }: { path: string; body?: unknown } & ButtonProps) {
  const action = useAction(() => download(path, body ? { method: "POST", body } : undefined), {
    success: (r) => (r.truncated ? `Saved ${r.name}. It holds the first records only; more exist.` : `Saved ${r.name}`),
  });
  return <Button busy={action.isPending} onClick={() => action.mutate()} {...props}>{!action.isPending && <Download />}{children}</Button>;
}

type ReportKind = Schemas["ReportIn"]["kind"];

/** Creates a stored report and saves the file. It also stays in the Reporting Centre. */
export function ReportButton({ kind, recordId, parameters, label = "Report", disabled, variant, size }: { kind: ReportKind; recordId?: string; parameters?: Record<string, unknown>; label?: string; disabled?: boolean } & Pick<ButtonProps, "variant" | "size">) {
  const router = useRouter();
  const make = useAction(
    async (format: "pdf" | "csv") => {
      const report = await unwrap(api().POST("/api/v1/reports", { body: { kind, format, record_id: recordId, parameters: parameters ?? {} } }));
      await download(`/api/v1/reports/${report.id}/download`);
      return report;
    },
    { refresh: ["/reports"], onSuccess: (r) => { toast.success(`Saved ${r.file.original_filename}`, { action: { label: "All reports", onClick: () => router.push("/reports") } }); } },
  );
  return (
    <Menu label="Create from stored records" trigger={<Button busy={make.isPending} disabled={disabled} variant={variant} size={size}>{!make.isPending && <FileText />}{label}</Button>}
      items={[{ label: "PDF document", onSelect: () => make.mutate("pdf") }, { label: "CSV table", onSelect: () => make.mutate("csv") }]} />
  );
}

/* ---------------------------------------------------------------- cases */

export interface CaseTarget {
  kind: "alert" | "flow" | "host" | "investigation";
  id: string | number;
}
export interface EvidenceTarget {
  kind: Schemas["EvidenceReferenceIn"]["kind"];
  id: string;
  title?: string;
}

interface CaseProps {
  targets?: CaseTarget[];
  evidence?: EvidenceTarget;
  suggestedTitle?: string;
  suggestedSeverity?: string;
  label?: string;
  onDone?: () => void;
}

/** Opens an investigation with the chosen records, or adds them to one that is already open. */
export function CaseButton({ targets = [], evidence, suggestedTitle = "", suggestedSeverity = "medium", label = "Investigate", onDone, ...button }: CaseProps & Omit<ButtonProps, "onClick">) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<"new" | "existing">("new");
  const [title, setTitle] = useState("");
  const [severity, setSeverity] = useState(suggestedSeverity);
  const [description, setDescription] = useState("");
  const [existing, setExisting] = useState("");
  const cases = useGet("/api/v1/investigations", { params: { query: { page_size: 50, sort: "updated_at" } } }, { enabled: open });
  const usable = cases.data?.items.filter((c) => !["resolved", "closed"].includes(c.status)) ?? [];
  const save = useAction(
    async () => {
      let id = existing;
      const alerts = targets.filter((t) => t.kind === "alert").map((t) => String(t.id));
      let rest = targets;
      if (mode === "new") {
        const created = await unwrap(api().POST("/api/v1/investigations", { body: { title: title.trim(), description, severity: severity as "low", alert_ids: alerts } }));
        id = created.id;
        rest = targets.filter((t) => t.kind !== "alert");
      }
      for (const t of rest) {
        try {
          await api().POST("/api/v1/investigations/{case_id}/links", { params: { path: { case_id: id } }, body: { kind: t.kind, id: t.id as string } });
        } catch (e) {
          // A record that the case already contains needs no second link.
          if (!(e instanceof ApiError && e.status === 409)) throw e;
        }
      }
      if (evidence) await api().POST("/api/v1/investigations/{case_id}/evidence/references", { params: { path: { case_id: id } }, body: { kind: evidence.kind, id: evidence.id, title: evidence.title, description: "" } });
      return id;
    },
    {
      refresh: ["/investigations", "/alerts", "/alert-groups", "/analytics"],
      onSuccess: (id) => {
        setOpen(false);
        onDone?.();
        toast.success(mode === "new" ? "Investigation opened" : "Added to the investigation", { action: { label: "Open it", onClick: () => router.push(`/investigations/${id}`) } });
        if (mode === "new") router.push(`/investigations/${id}`);
      },
    },
  );
  return (
    <>
      <Button {...button} onClick={() => { setTitle(suggestedTitle.slice(0, 200)); setSeverity(suggestedSeverity); setOpen(true); }}><FolderPlus />{label}</Button>
      <Dialog open={open} onOpenChange={setOpen} title={evidence && !targets.length ? "Add as evidence" : `Investigate ${targets.length > 1 ? `${targets.length} records` : "this record"}`} description="The records are linked, and a snapshot of each one is kept with the case."
        footer={<><Button onClick={() => setOpen(false)}>Cancel</Button><Button variant="primary" busy={save.isPending} disabled={mode === "new" ? !title.trim() : !existing} onClick={() => save.mutate()}>{mode === "new" ? "Open investigation" : "Add to investigation"}</Button></>}>
        <div className="space-y-4">
          <Segmented label="Where to add" value={mode} onChange={setMode} options={[{ value: "new", label: "New investigation" }, { value: "existing", label: "Existing investigation" }]} />
          {mode === "new" ? (
            <>
              <Field label="Title" required>{(p) => <Input {...p} value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />}</Field>
              <Field label="Severity" hint="How urgent the review is">{(p) => <Select {...p} value={severity} onChange={setSeverity} options={optionsOf(SEVERITIES, humanise)} />}</Field>
              <Field label="Description">{(p) => <Textarea {...p} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="What made you look into this?" />}</Field>
            </>
          ) : usable.length === 0 && cases.data ? <Notice>No investigation is open. Start a new one.</Notice> : (
            <Field label="Open investigation" required>{(p) => <Select {...p} value={existing} onChange={setExisting} placeholder="Choose an investigation" options={usable.map((c) => ({ value: c.id, label: `${c.reference} ${c.title}`, hint: `${humanise(c.status)}, ${humanise(c.severity)}` }))} />}</Field>
          )}
        </div>
      </Dialog>
    </>
  );
}

export function CaseLink({ item }: { item: Schemas["CaseOut"] }) {
  return (
    <Link href={`/${item.kind}s/${item.id}`} className="flex items-center gap-2.5 rounded-md border bg-base px-3 py-2 hover:border-line-strong hover:bg-raised">
      <SeverityTag severity={item.severity} /><span className="font-mono text-xs text-dim">{item.reference}</span><span className="min-w-0 flex-1 truncate text-sm">{item.title}</span><span className="text-xs text-dim">{humanise(item.status)}</span>
    </Link>
  );
}

/* ---------------------------------------------------------------- distributions */

export interface QuantileSet { low: number; q1: number; median: number; q3: number; high: number }

/** Distribution as a strip: line from p1 to p99, box for the middle half, tick for the median. Very long ranges use a logarithmic scale. */
export function QuantileStrip({ q, value, className }: { q: QuantileSet; value?: number | null; className?: string }) {
  const points = [q.low, q.high, ...(value != null ? [value] : [])];
  const min = Math.min(...points);
  const max = Math.max(...points);
  const log = min >= 0 && max > 1000 && q.median < max / 50;
  const f = (v: number) => (log ? Math.log10(v + 1) : v);
  const span = f(max) - f(min);
  const x = (v: number) => (span ? ((f(v) - f(min)) / span) * 100 : 50);
  const outside = value != null && (value < q.low || value > q.high);
  return (
    <Tip text={`p1 ${q.low.toPrecision(4)}, p25 ${q.q1.toPrecision(4)}, median ${q.median.toPrecision(4)}, p75 ${q.q3.toPrecision(4)}, p99 ${q.high.toPrecision(4)}${log ? ". Logarithmic scale" : ""}`}>
      <span className={cn("relative block h-4 w-full min-w-28", className)}>
        <span className="absolute top-[7px] h-0.5 rounded bg-line-strong" style={{ left: `${x(q.low)}%`, width: `${x(q.high) - x(q.low)}%` }} />
        <span className="absolute top-1 h-2 rounded-[2px] bg-accent-deep" style={{ left: `${x(q.q1)}%`, width: `max(2px, ${x(q.q3) - x(q.q1)}%)` }} />
        <span className="absolute top-0.5 h-3 w-0.5 -translate-x-px bg-ink" style={{ left: `${x(q.median)}%` }} />
        {value != null && <span className={cn("absolute top-[3px] size-2.5 -translate-x-1/2 rounded-full border-2 border-card", outside ? "bg-high" : "bg-accent")} style={{ left: `${x(value)}%` }} />}
      </span>
    </Tip>
  );
}

