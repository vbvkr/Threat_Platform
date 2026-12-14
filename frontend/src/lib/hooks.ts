"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";

import { useGet, type Schemas } from "./api";

/** Filters, pages and tabs live in the address, so a link or the back button restores the exact view. */
export function useUrlState() {
  const params = useSearchParams();
  const router = useRouter();
  const path = usePathname();
  const set = useCallback(
    (changes: Record<string, string | number | boolean | null | undefined>, options: { keepPage?: boolean } = {}) => {
      const next = new URLSearchParams(window.location.search);
      for (const [k, v] of Object.entries(changes)) {
        if (v === undefined || v === null || v === "" || v === false) next.delete(k);
        else next.set(k, String(v));
      }
      if (!options.keepPage && !("page" in changes)) next.delete("page");
      const query = next.toString();
      router.replace(query ? `${path}?${query}` : path, { scroll: false });
    },
    [path, router],
  );
  return useMemo(() => {
    const get = (k: string) => params.get(k) ?? undefined;
    return { get, flag: (k: string) => params.get(k) === "true", int: (k: string, fallback: number) => Number(params.get(k)) || fallback, set, active: (keys: string[]) => keys.filter((k) => params.get(k)).length };
  }, [params, set]);
}

export type UrlState = ReturnType<typeof useUrlState>;

/** Paging and sorting parameters in the form that every list of the API accepts. */
export function usePaging(url: UrlState, defaults: { size?: number; sort?: string; order?: "asc" | "desc" } = {}) {
  return {
    page: url.int("page", 1),
    page_size: url.int("size", defaults.size ?? 25),
    sort: url.get("sort") ?? defaults.sort,
    order: (url.get("order") as "asc" | "desc" | undefined) ?? defaults.order ?? "desc",
  };
}

export function useDebounced<T>(value: T, delay = 350): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), delay);
    return () => clearTimeout(timer);
  }, [value, delay]);
  return settled;
}

export const isActive = (status: string | undefined | null) => status === "pending" || status === "running" || status === "processing";

/** Follows a job until it ends. */
export function useJob(id: string | null | undefined) {
  return useGet("/api/v1/jobs/{job_id}", { params: { path: { job_id: id ?? "" } } }, { enabled: Boolean(id), refetchInterval: (q) => (q.state.data && !isActive(q.state.data.status) ? false : 1200) });
}

export type Job = Schemas["JobOut"];

/** A time range as the address stores it: a preset such as "24h", or two explicit limits. */
export const RANGES = [
  { value: "1h", label: "Last hour", hours: 1 },
  { value: "24h", label: "Last 24 hours", hours: 24 },
  { value: "7d", label: "Last 7 days", hours: 168 },
  { value: "30d", label: "Last 30 days", hours: 720 },
] as const;

export function useTimeRange(url: UrlState) {
  const range = url.get("range");
  const from = url.get("from");
  const to = url.get("to");
  return useMemo(() => {
    const preset = RANGES.find((r) => r.value === range);
    if (preset) {
      // Rounded to the minute so that the same view keeps the same request.
      // eslint-disable-next-line react-hooks/purity -- "last hour" is relative to the clock
      const minute = Math.floor(Date.now() / 60_000) * 60_000;
      return { time_from: new Date(minute - preset.hours * 3_600_000).toISOString(), time_to: undefined, label: preset.label as string };
    }
    return { time_from: from, time_to: to, label: from || to ? "Custom range" : "All time" };
  }, [range, from, to]);
}
