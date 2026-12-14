"use client";

import type { EChartsCoreOption, EChartsType } from "echarts/core";
import { ChartNoAxesColumn, Table2 } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";

import { Empty, Panel, Skeleton } from "@/components/ui/display";
import { Button } from "@/components/ui/button";
import { Tip } from "@/components/ui/overlay";
import { cn } from "@/lib/utils";

/** ECharts is loaded once, and only when the first chart is shown. */
let library: Promise<typeof import("echarts/core")> | undefined;
const load = () =>
  (library ??= (async () => {
    const [core, charts, components, features, renderers] = await Promise.all([
      import("echarts/core"), import("echarts/charts"), import("echarts/components"), import("echarts/features"), import("echarts/renderers"),
    ]);
    core.use([
      charts.LineChart, charts.BarChart, charts.HeatmapChart, charts.ScatterChart,
      components.GridComponent, components.TooltipComponent, components.LegendComponent, components.VisualMapComponent, components.MarkLineComponent, components.DataZoomComponent, components.AriaComponent,
      features.LabelLayout, renderers.CanvasRenderer,
    ]);
    return core;
  })());

/** The canvas does not inherit the font of the page, so the loaded family is named here. */
const FONT = "GeistSans, ui-sans-serif, system-ui, sans-serif";
export const INK = { ink: "#e8edf0", soft: "#a9b5bc", dim: "#8494a0", grid: "#1c262c", axis: "#2a373f", surface: "#101619" };

export const tooltip = {
  backgroundColor: "#151d22", borderColor: "#2a373f", borderWidth: 1, padding: [8, 10], textStyle: { color: INK.ink, fontSize: 12, fontFamily: FONT },
  extraCssText: "border-radius:6px;box-shadow:0 12px 32px -10px rgb(0 0 0/.8);max-width:340px;white-space:normal", confine: true, appendTo: undefined,
};
export const axisLabel = { color: INK.dim, fontSize: 11, fontFamily: FONT, hideOverlap: true };
export const axisName = { nameTextStyle: { color: INK.dim, fontSize: 11, fontFamily: FONT }, nameLocation: "middle" as const };

interface ChartProps {
  option: EChartsCoreOption;
  height?: number | string;
  label: string;
  onPick?: (p: { name: string; seriesName?: string; dataIndex: number; value: unknown; data: unknown }) => void;
  className?: string;
}

export function Chart({ option, height = 240, label, onPick, className }: ChartProps) {
  const box = useRef<HTMLDivElement>(null);
  const chart = useRef<EChartsType | null>(null);
  const pick = useRef(onPick);
  const latest = useRef(option);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    pick.current = onPick;
  }, [onPick]);

  useEffect(() => {
    let closed = false;
    let observer: ResizeObserver | undefined;
    void load().then((core) => {
      if (closed || !box.current) return;
      const instance = core.init(box.current, undefined, { renderer: "canvas" });
      chart.current = instance;
      instance.on("click", (p) => pick.current?.(p as never));
      instance.setOption(withDefaults(latest.current, label));
      observer = new ResizeObserver(() => instance.resize());
      observer.observe(box.current);
      setReady(true);
    });
    return () => {
      closed = true;
      observer?.disconnect();
      chart.current?.dispose();
      chart.current = null;
    };
    // The chart lives as long as its box. Options are applied below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    latest.current = option;
    chart.current?.setOption(withDefaults(option, label), { notMerge: true, lazyUpdate: true });
  }, [option, label]);

  return (
    <div className={cn("relative w-full", className)} style={{ height }}>
      {!ready && <Skeleton className="absolute inset-0" />}
      <div ref={box} role="img" aria-label={label} className={cn("h-full w-full", onPick && "[&_canvas]:cursor-pointer")} />
    </div>
  );
}

function withDefaults(option: EChartsCoreOption, label: string): EChartsCoreOption {
  const reduced = typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  return {
    useUTC: true, animation: !reduced, animationDuration: 350, animationDurationUpdate: 200, textStyle: { fontFamily: FONT, color: INK.soft },
    aria: { enabled: true, label: { description: label } }, ...option,
  };
}

export interface TableView {
  columns: string[];
  rows: (string | number)[][];
}

interface ChartPanelProps {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  className?: string;
  /** Nothing to draw: the panel says why instead of showing empty axes. */
  empty?: ReactNode;
  /** The same numbers as text, for exact reading and for assistive technology. */
  table?: TableView;
  children: ReactNode;
  footer?: ReactNode;
}

export function ChartPanel({ title, description, actions, className, empty, table, children, footer }: ChartPanelProps) {
  const [asTable, setAsTable] = useState(false);
  return (
    <Panel title={title} description={description} className={className}
      actions={<>{actions}{table && !empty && (
        <Tip text={asTable ? "Show the chart" : "Show the numbers"}>
          <Button variant="ghost" size="icon-sm" aria-pressed={asTable} aria-label={asTable ? "Show the chart" : "Show the numbers as a table"} onClick={() => setAsTable(!asTable)}>{asTable ? <ChartNoAxesColumn /> : <Table2 />}</Button>
        </Tip>)}</>}>
      {empty ? (typeof empty === "string" ? <Empty title={empty} className="h-full py-8" /> : empty) : asTable && table ? <NumbersTable {...table} /> : children}
      {footer && !empty && <p className="mt-3 text-xs text-dim">{footer}</p>}
    </Panel>
  );
}

export function NumbersTable({ columns, rows }: TableView) {
  return (
    <div className="max-h-80 overflow-auto">
      <table className="w-full text-xs">
        <thead className="sticky top-0 bg-card"><tr>{columns.map((c, i) => <th key={c} className={cn("border-b py-1.5 pr-3 font-medium text-dim", i ? "text-right" : "text-left")}>{c}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i} className="border-b border-line/60">{r.map((v, j) => <td key={j} className={cn("py-1 pr-3 num", j ? "text-right text-ink" : "text-soft")}>{v}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}
