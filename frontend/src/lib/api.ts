"use client";

import { useMutation, useQuery, useQueryClient, type UseQueryOptions } from "@tanstack/react-query";
import createClient, { type MaybeOptionalInit } from "openapi-fetch";
import type { PathsWithMethod } from "openapi-typescript-helpers";
import { toast } from "sonner";

import { demoFetch, ONLINE_DEMO } from "./online-demo";
import type { components, paths } from "./schema";

export type Schemas = components["schemas"];
export type Page<T> = { items: T[]; total: number; page: number; page_size: number; pages: number };

declare global {
  interface Window {
    __TP_API__?: string;
  }
}

export const apiUrl = () => (typeof window === "undefined" ? "http://127.0.0.1:8000" : (window.__TP_API__ ?? "http://127.0.0.1:8000"));

/** An answer of the API that is not a success. `code` decides, `message` is shown. */
export class ApiError extends Error {
  constructor(message: string, readonly code: string, readonly status: number, readonly details?: unknown, readonly requestId?: string) {
    super(message);
    this.name = "ApiError";
  }
}

export const OFFLINE = "offline";

export async function toError(response: Response): Promise<ApiError> {
  const body = await response.json().catch(() => null);
  const e = body?.error;
  return new ApiError(e?.message ?? `The server answered with status ${response.status}.`, e?.code ?? "http_error", response.status, e?.details, e?.request_id);
}

async function request(input: Request): Promise<Response> {
  let response: Response;
  try {
    response = await (ONLINE_DEMO ? demoFetch(input) : fetch(input));
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === "AbortError") throw cause;
    throw new ApiError(`No connection to the analysis server at ${apiUrl()}.`, OFFLINE, 0);
  }
  if (!response.ok) throw await toError(response);
  return response;
}

let client: ReturnType<typeof createClient<paths>> | undefined;

/** Typed by the OpenAPI description of the backend: `npm run api` writes it again. */
export function api() {
  // Repeated keys are what FastAPI expects for a list in the query string.
  client ??= createClient<paths>({ baseUrl: apiUrl(), fetch: request, querySerializer: { array: { style: "form", explode: true } } });
  return client;
}

type Get = PathsWithMethod<paths, "get">;
type GetInit<P extends Get> = MaybeOptionalInit<paths[P], "get">;
type JsonOf<T> = T extends { responses: { 200: { content: { "application/json": infer R } } } } ? R : never;
export type Answer<P extends Get> = JsonOf<paths[P]["get"]>;

const pathOf = (init: unknown) => JSON.stringify((init as { params?: { path?: unknown } } | undefined)?.params?.path ?? null);

type Options<T> = Omit<UseQueryOptions<T, ApiError>, "queryKey" | "queryFn">;

/**
 * Reads one endpoint. Where the API describes only "object", pass the recorded shape as T:
 * `useGet<"/api/v1/hunting/fields", HuntFields>(...)`.
 */
export function useGet<P extends Get, T = Answer<P>>(path: P, init?: GetInit<P>, options?: Options<T>) {
  return useQuery<T, ApiError>({
    queryKey: [path, init ?? null],
    queryFn: async ({ signal }) => {
      const call = api().GET as (p: string, i: unknown) => Promise<{ data?: unknown }>;
      const { data } = await call(path, { ...(init as object), signal });
      return data as T;
    },
    // Another page or filter of the same record may show the old rows for a moment; another record never does.
    placeholderData: ((previous: T | undefined, query?: { queryKey: readonly unknown[] }) => (pathOf(query?.queryKey[1]) === pathOf(init) ? previous : undefined)) as never,
    ...options,
  });
}

export function useInvalidate() {
  const queries = useQueryClient();
  return (...prefixes: string[]) =>
    queries.invalidateQueries({ predicate: (q) => prefixes.length === 0 || prefixes.some((p) => String(q.queryKey[0]).startsWith(`/api/v1${p}`)) });
}

interface ActionOptions<V, R> {
  /** Endpoint prefixes to read again after success, without /api/v1. */
  refresh?: string[];
  success?: string | ((result: R, variables: V) => string | undefined);
  onSuccess?: (result: R, variables: V) => void;
  /** The form shows the error itself. */
  quiet?: boolean;
}

/** A change on the server with feedback. Errors are always shown, never swallowed. */
export function useAction<V = void, R = unknown>(run: (variables: V) => Promise<R>, options: ActionOptions<V, R> = {}) {
  const refresh = useInvalidate();
  return useMutation<R, ApiError, V>({
    mutationFn: run,
    onSuccess: (result, variables) => {
      if (options.refresh) void refresh(...options.refresh);
      const text = typeof options.success === "function" ? options.success(result, variables) : options.success;
      if (text) toast.success(text);
      options.onSuccess?.(result, variables);
    },
    onError: (error) => {
      if (!options.quiet) toast.error(error.message, { description: problemDetails(error) });
    },
  });
}

/** Field errors of a refused request, as one readable line each. */
export function problems(error: ApiError | null | undefined): string[] {
  const d = error?.details;
  const list = Array.isArray(d) ? d : d && typeof d === "object" ? ((d as { errors?: unknown[]; problems?: unknown[] }).errors ?? (d as { problems?: unknown[] }).problems) : null;
  if (!Array.isArray(list)) return [];
  return list.map((item) => {
    if (typeof item === "string") return item;
    const { field, loc, path, message, msg, reason } = item as Record<string, unknown>;
    const where = field ?? path ?? (Array.isArray(loc) ? loc.filter((l) => l !== "body").join(" › ") : loc);
    const what = message ?? msg ?? reason ?? JSON.stringify(item);
    return where ? `${where}: ${what}` : String(what);
  });
}

const problemDetails = (error: ApiError) => problems(error).slice(0, 4).join("\n") || undefined;

/** Result of an openapi-fetch call; failures have already been thrown. */
export async function unwrap<T>(call: Promise<{ data?: T }>): Promise<T> {
  return (await call).data as T;
}

export interface UploadState {
  loaded: number;
  total: number;
}

/** Multipart upload with real progress from the browser, which fetch cannot report. */
export function upload<R>(path: string, fields: Record<string, string | File | undefined>, onProgress: (s: UploadState) => void, signal?: AbortSignal): Promise<R> {
  if (ONLINE_DEMO) return Promise.reject(new ApiError("The online demonstration is read only. Install ThreatPlatform to upload your own files.", "read_only_demo", 403));
  return new Promise((resolve, reject) => {
    const form = new FormData();
    for (const [name, value] of Object.entries(fields)) if (value !== undefined && value !== "") form.append(name, value);
    const xhr = new XMLHttpRequest();
    xhr.open("POST", apiUrl() + path);
    xhr.responseType = "json";
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress({ loaded: e.loaded, total: e.total });
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) return resolve(xhr.response as R);
      const e = xhr.response?.error;
      reject(new ApiError(e?.message ?? `The server answered with status ${xhr.status}.`, e?.code ?? "http_error", xhr.status, e?.details, e?.request_id));
    };
    xhr.onerror = () => reject(new ApiError(`The upload was interrupted. Check that the analysis server at ${apiUrl()} is running.`, OFFLINE, 0));
    xhr.onabort = () => reject(new ApiError("The upload was cancelled.", "cancelled", 0));
    signal?.addEventListener("abort", () => xhr.abort());
    xhr.send(form);
  });
}

/** Saves a file answer of the API. Returns the true total when the server shortened an export. */
export async function download(path: string, init?: { method?: "GET" | "POST"; body?: unknown }): Promise<{ name: string; truncated: boolean }> {
  const response = await request(
    new Request(apiUrl() + path, {
      method: init?.method ?? "GET",
      headers: init?.body ? { "Content-Type": "application/json" } : undefined,
      body: init?.body ? JSON.stringify(init.body) : undefined,
    }),
  );
  const header = response.headers.get("Content-Disposition") ?? "";
  const encoded = /filename\*=(?:utf-8|UTF-8)''([^;]+)/.exec(header)?.[1];
  const name = encoded ? decodeURIComponent(encoded) : (/filename="?([^";]+)"?/.exec(header)?.[1] ?? "download");
  const truncated = response.headers.get("X-Export-Truncated");
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
  return { name, truncated: truncated != null && truncated.toLowerCase() !== "false" };
}
