"use client";

import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, ChevronsUpDown } from "lucide-react";
import { useRouter } from "next/navigation";
import type { KeyboardEvent, MouseEvent, ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Empty, Failure, Skeleton } from "@/components/ui/display";
import { Checkbox, Select } from "@/components/ui/form";
import type { ApiError, Page } from "@/lib/api";
import { count } from "@/lib/format";
import type { UrlState } from "@/lib/hooks";
import { cn } from "@/lib/utils";

export interface Column<T> {
  key: string;
  header: ReactNode;
  cell: (row: T) => ReactNode;
  /** Name that the API sorts by. Only columns the server can sort have one. */
  sort?: string;
  align?: "right";
  className?: string;
  /** Hidden on narrower screens, where the detail view still shows the value. */
  from?: "md" | "lg" | "xl" | "2xl";
}

const FROM = { md: "hidden md:table-cell", lg: "hidden lg:table-cell", xl: "hidden xl:table-cell", "2xl": "hidden 2xl:table-cell" };

interface TableProps<T> {
  columns: Column<T>[];
  rows: T[] | undefined;
  rowKey: (row: T) => string | number;
  href?: (row: T) => string | undefined;
  onRow?: (row: T) => void;
  isSelected?: (row: T) => boolean;
  empty?: ReactNode;
  label: string;
  sort?: string;
  order?: "asc" | "desc";
  onSort?: (sort: string, order: "asc" | "desc") => void;
  selection?: { ids: Set<string>; change: (ids: Set<string>) => void };
  stale?: boolean;
  skeleton?: number;
}

export function Table<T>({ columns, rows, rowKey, href, onRow, isSelected, empty, label, sort, order, onSort, selection, stale, skeleton = 8 }: TableProps<T>) {
  const router = useRouter();
  const clickable = Boolean(href || onRow);

  const open = (row: T, event: MouseEvent | KeyboardEvent) => {
    const target = href?.(row);
    if (onRow) return onRow(row);
    if (!target) return;
    if (event.ctrlKey || event.metaKey) window.open(target, "_blank", "noopener");
    else router.push(target);
  };

  const all = rows?.map((r) => String(rowKey(r))) ?? [];
  const chosen = all.filter((id) => selection?.ids.has(id)).length;

  if (rows?.length === 0) return empty ?? <Empty title="Nothing here yet" />;
  return (
    <div className={cn("overflow-x-auto transition-opacity", stale && "opacity-60")}>
      <table className="w-full border-collapse text-sm" aria-label={label} aria-busy={rows === undefined}>
        <thead>
          <tr className="border-b bg-base/60 text-left">
            {selection && (
              <th className="w-9 px-3 py-2">
                <Checkbox aria-label="Select all rows on this page" checked={chosen === 0 ? false : chosen === all.length ? true : "indeterminate"}
                  onCheckedChange={(on) => { const next = new Set(selection.ids); all.forEach((id) => (on ? next.add(id) : next.delete(id))); selection.change(next); }} />
              </th>
            )}
            {columns.map((c) => {
              const sorted = c.sort && sort === c.sort;
              return (
                <th key={c.key} scope="col" aria-sort={sorted ? (order === "asc" ? "ascending" : "descending") : undefined}
                  className={cn("h-8 whitespace-nowrap px-3 text-xs font-medium text-dim", c.align === "right" && "text-right", c.from && FROM[c.from], c.className)}>
                  {c.sort && onSort ? (
                    <button type="button" onClick={() => onSort(c.sort!, sorted && order === "desc" ? "asc" : "desc")} className={cn("inline-flex items-center gap-1 hover:text-ink", sorted && "text-ink")}>
                      {c.header}
                      {sorted ? order === "asc" ? <ArrowUp className="size-3" /> : <ArrowDown className="size-3" /> : <ChevronsUpDown className="size-3 opacity-50" />}
                    </button>
                  ) : c.header}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {rows === undefined
            ? Array.from({ length: skeleton }, (_, i) => (
                <tr key={i} className="border-b border-line/60">
                  {selection && <td />}
                  {columns.map((c, j) => <td key={c.key} className={cn("px-3 py-2.5", c.from && FROM[c.from])}><Skeleton className={cn("h-3.5", (i + j) % 3 ? "w-3/5" : "w-4/5")} /></td>)}
                </tr>
              ))
            : rows.map((row) => {
                const id = String(rowKey(row));
                const picked = selection?.ids.has(id) || isSelected?.(row);
                return (
                  <tr key={id} tabIndex={clickable ? 0 : undefined} data-selected={picked || undefined}
                    onClick={clickable ? (e) => { if (!window.getSelection()?.toString()) open(row, e); } : undefined}
                    onKeyDown={clickable ? (e) => { if (e.key === "Enter" && e.target === e.currentTarget) open(row, e); } : undefined}
                    className={cn("border-b border-line/60 transition-colors last:border-b-0 data-[selected]:bg-accent/[0.07]", clickable && "cursor-pointer hover:bg-raised/70 focus-visible:bg-raised focus-visible:outline-offset-[-2px]")}>
                    {selection && (
                      <td className="px-3" onClick={(e) => e.stopPropagation()}>
                        <Checkbox aria-label="Select row" checked={selection.ids.has(id)} onCheckedChange={(on) => { const next = new Set(selection.ids); if (on) next.add(id); else next.delete(id); selection.change(next); }} />
                      </td>
                    )}
                    {columns.map((c) => <td key={c.key} className={cn("max-w-[26rem] px-3 py-2 align-middle text-soft", c.align === "right" && "text-right num", c.from && FROM[c.from], c.className)}>{c.cell(row)}</td>)}
                  </tr>
                );
              })}
        </tbody>
      </table>
    </div>
  );
}

export function Pager({ page, pages, total, size, onPage, onSize, noun = "records" }: { page: number; pages: number; total: number; size: number; onPage: (p: number) => void; onSize?: (s: number) => void; noun?: string }) {
  if (total === 0) return null;
  const first = (page - 1) * size + 1;
  return (
    <nav aria-label="Pages" className="flex flex-wrap items-center justify-between gap-3 border-t px-3 py-2 text-xs text-dim">
      <span className="num">{count(first)}–{count(Math.min(page * size, total))} of {count(total)} {noun}</span>
      <div className="flex items-center gap-2">
        {onSize && total > 10 && <Select aria-label="Rows per page" className="h-7 w-28 text-xs" value={String(size)} onChange={(v) => onSize(Number(v))} options={[10, 25, 50, 100].map((n) => ({ value: String(n), label: `${n} rows` }))} />}
        <Button size="icon-sm" aria-label="Previous page" disabled={page <= 1} onClick={() => onPage(page - 1)}><ChevronLeft /></Button>
        <span className="num">{count(page)} / {count(Math.max(pages, 1))}</span>
        <Button size="icon-sm" aria-label="Next page" disabled={page >= pages} onClick={() => onPage(page + 1)}><ChevronRight /></Button>
      </div>
    </nav>
  );
}

interface PagedProps<T> extends Omit<TableProps<T>, "rows" | "sort" | "order" | "onSort" | "stale"> {
  query: { data: Page<T> | undefined; error: ApiError | null; isPlaceholderData: boolean; refetch: () => unknown };
  url: UrlState;
  paging: { sort?: string; order: "asc" | "desc" };
  noun?: string;
}

/** A server-side list: the API pages and sorts, the address remembers where the user was. */
export function PagedTable<T>({ query, url, paging, noun, ...table }: PagedProps<T>) {
  if (query.error && !query.data) return <Failure error={query.error} retry={() => query.refetch()} />;
  const data = query.data;
  return (
    <>
      <Table {...table} rows={data?.items} stale={query.isPlaceholderData} sort={paging.sort} order={paging.order} onSort={(sort, order) => url.set({ sort, order })} />
      {data && <Pager page={data.page} pages={data.pages} total={data.total} size={data.page_size} noun={noun} onPage={(page) => url.set({ page })} onSize={(size) => url.set({ size })} />}
    </>
  );
}
