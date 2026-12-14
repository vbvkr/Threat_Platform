"use client";

import { LoaderCircle, Radio } from "lucide-react";
import Link from "next/link";

import { StatusTag } from "@/components/domain";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/display";
import { Popover, Tip } from "@/components/ui/overlay";
import { api, useAction, useGet, type Schemas } from "@/lib/api";
import { ago, humanise } from "@/lib/format";
import { isActive } from "@/lib/hooks";
import { cn } from "@/lib/utils";

/** Live capture status and the queue of background work, visible from every page. */
export function Activity({ jobs, offline }: { jobs: Schemas["JobOut"][] | undefined; offline: boolean }) {
  const sessions = useGet("/api/v1/monitoring/sessions", { params: { query: { kind: "live", page_size: 1 } } }, { refetchInterval: 10_000 });
  const cancel = useAction((id: string) => api().POST("/api/v1/jobs/{job_id}/cancel", { params: { path: { job_id: id } } }), { refresh: ["/jobs"], success: "Cancellation requested" });
  const live = sessions.data?.items.find((s) => s.status === "running");
  const running = jobs?.filter((j) => isActive(j.status)) ?? [];
  return (
    <>
      {live && (
        <Tip text={`Live capture on ${live.interface ?? "an interface"}`}>
          <Link href={`/monitoring/${live.id}`} className="flex h-8 items-center gap-1.5 rounded-md border border-good/40 bg-good/10 px-2.5 text-xs font-medium text-[#7fd6b6]"><Radio className="size-3.5 animate-sheen" aria-hidden />Live</Link>
        </Tip>
      )}
      <Popover className="w-88 p-0" trigger={
        <Button variant="secondary" className={cn(running.length > 0 && "border-accent/45")} aria-label={running.length ? `${running.length} background jobs active` : "Background jobs"}>
          {running.length > 0 ? <LoaderCircle className="animate-spin text-accent" /> : <span className={cn("size-1.5 rounded-full", offline ? "bg-critical" : "bg-good")} aria-hidden />}
          <span className="hidden sm:inline">{offline ? "Offline" : running.length ? `${running.length} running` : "Ready"}</span>
        </Button>}>
        <p className="border-b px-4 py-2.5 text-sm font-semibold">Background work</p>
        <ul className="max-h-96 divide-y divide-line overflow-y-auto">
          {jobs?.map((j) => (
            <li key={j.id} className="px-4 py-2.5">
              <div className="flex items-center justify-between gap-3"><span className="truncate text-sm">{humanise(j.type)}</span><StatusTag status={j.status} /></div>
              {isActive(j.status) ? (
                <>
                  <Progress value={j.progress_percent} label={humanise(j.type)} className="mt-2" />
                  <div className="mt-1.5 flex items-center justify-between gap-3 text-xs text-dim">
                    <span className="truncate">{j.progress_message ?? (j.status === "pending" ? "Waiting. One job runs at a time." : "Working")}</span>
                    <Button variant="link" className="text-xs" disabled={j.cancel_requested} onClick={() => cancel.mutate(j.id)}>{j.cancel_requested ? "Cancelling" : "Cancel"}</Button>
                  </div>
                </>
              ) : <p className="mt-0.5 truncate text-xs text-dim" title={j.error_message ?? undefined}>{j.error_message ?? ago(j.completed_at)}</p>}
            </li>
          ))}
          {jobs?.length === 0 && <li className="px-4 py-6 text-center text-sm text-dim">No background work yet</li>}
        </ul>
      </Popover>
    </>
  );
}
