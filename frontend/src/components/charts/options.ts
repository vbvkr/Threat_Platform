import type { EChartsCoreOption } from "echarts/core";

import { SERIES } from "@/lib/domain";
import { bytes, compact, count, number, percent, shortTime } from "@/lib/format";

import { axisLabel, axisName, INK, tooltip } from "./chart";

type Format = (v: number) => string;

const escape = (text: unknown) => String(text).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!);
const line = (color: string, name: unknown, value: string) =>
  `<div style="display:flex;gap:16px;justify-content:space-between;align-items:center"><span style="color:${INK.soft}"><i style="display:inline-block;width:8px;height:8px;border-radius:2px;background:${color};margin-right:6px"></i>${escape(name)}</span><b style="font-weight:600;font-variant-numeric:tabular-nums">${value}</b></div>`;
const head = (text: unknown) => `<div style="color:${INK.dim};margin-bottom:4px">${escape(text)}</div>`;

const valueAxis = (format: Format = compact, name?: string) => ({
  type: "value" as const, axisLabel: { ...axisLabel, formatter: format }, splitLine: { lineStyle: { color: INK.grid } }, axisLine: { show: false }, axisTick: { show: false }, splitNumber: 4,
  ...(name ? { name, ...axisName, nameGap: 46 } : {}),
});
const legend = (show: boolean) => ({ show, type: "scroll" as const, top: 0, left: 0, itemWidth: 8, itemHeight: 8, itemGap: 14, icon: "roundRect", textStyle: { color: INK.soft, fontSize: 11 }, pageIconColor: INK.soft, pageIconInactiveColor: INK.axis, pageTextStyle: { color: INK.dim } });

export interface Series {
  name: string;
  color: string;
  points: [number, number][];
}

/** Values over time. Counts are stacked columns; a single measure is a filled line. */
export function timeSeries(given: Series[], { kind = "bar", format = compact, zoom = false, step }: { kind?: "bar" | "area"; format?: Format; zoom?: boolean; step?: number } = {}): EChartsCoreOption {
  const many = given.length > 1;
  // ECharts stacks by position in the list, so every series needs a value at every time that occurs.
  const times = [...new Set(given.flatMap((s) => s.points.map((p) => p[0])))].sort((a, b) => a - b);
  const series = many && kind === "bar" ? given.map((s) => { const known = new Map(s.points); return { ...s, points: times.map((t) => [t, known.get(t) ?? 0] as [number, number]) }; }) : given;
  return {
    grid: { left: 4, right: 12, top: many ? 30 : 12, bottom: zoom ? 34 : 4, outerBoundsMode: "same", outerBoundsContain: "axisLabel" },
    legend: legend(many),
    tooltip: {
      ...tooltip, trigger: "axis", axisPointer: { type: "line", lineStyle: { color: INK.axis } },
      formatter: (items: { value: [number, number]; color: string; seriesName: string }[]) =>
        head(`${shortTime(items[0].value[0])} UTC`) + items.filter((i) => i.value[1]).map((i) => line(i.color, i.seriesName, format(i.value[1]))).join(""),
    },
    xAxis: { type: "time", axisLabel: { ...axisLabel, formatter: { year: "{yyyy}", month: "{MMM} {yyyy}", day: "{d} {MMM}", hour: "{HH}:{mm}", minute: "{HH}:{mm}", second: "{HH}:{mm}:{ss}" } }, axisLine: { lineStyle: { color: INK.axis } }, axisTick: { show: false }, splitLine: { show: false }, ...(step ? { minInterval: step } : {}) },
    yAxis: { ...valueAxis(format), ...(format === compact ? { minInterval: 1 } : {}) },
    dataZoom: zoom ? [{ type: "inside" }, { type: "slider", height: 14, bottom: 2, borderColor: "transparent", backgroundColor: "#0b1114", fillerColor: "rgba(56,189,216,.12)", handleStyle: { color: "#38bdd8" }, dataBackground: { lineStyle: { opacity: 0 }, areaStyle: { opacity: 0 } }, showDetail: false, brushSelect: false }] : undefined,
    series: series.map((s) => kind === "bar"
      ? { name: s.name, type: "bar", stack: "all", data: s.points.map((value) => (value[1] ? value : { value, itemStyle: { borderWidth: 0 } })), barMaxWidth: 14, barMinWidth: 2, itemStyle: { color: s.color, borderColor: INK.surface, borderWidth: many ? 0.5 : 0, borderRadius: many ? 0 : [2, 2, 0, 0] }, emphasis: { focus: "series" } }
      : { name: s.name, type: "line", data: s.points, showSymbol: s.points.length < 3, symbolSize: 8, lineStyle: { width: 2, color: s.color }, itemStyle: { color: s.color, borderColor: INK.surface, borderWidth: 2 }, areaStyle: many ? undefined : { color: s.color, opacity: 0.1 } }),
  };
}

export interface Bar {
  name: string;
  value: number;
  color?: string;
  note?: string;
}

/** Ranked magnitudes. The value stands at the end of each bar. */
export function bars(items: Bar[], { format = count, color = SERIES[0], diverging = false, max, labelWidth = 150 }: { format?: Format; color?: string; diverging?: boolean; max?: number; labelWidth?: number } = {}): EChartsCoreOption {
  return {
    grid: { left: 4, right: diverging ? 60 : 64, top: 4, bottom: diverging ? 4 : 0, outerBoundsMode: "same", outerBoundsContain: "axisLabel" },
    tooltip: { ...tooltip, trigger: "item", formatter: (p: { dataIndex: number }) => { const b = items[p.dataIndex]; return line(b.color ?? color, b.name, format(b.value)) + (b.note ? `<div style="color:${INK.dim};margin-top:4px">${escape(b.note)}</div>` : ""); } },
    xAxis: { type: "value", show: diverging, boundaryGap: diverging ? ["18%", "8%"] : undefined, max: max ?? (diverging ? undefined : "dataMax"), axisLabel: { ...axisLabel, formatter: format }, splitLine: { show: false }, axisLine: { show: false } },
    yAxis: { type: "category", inverse: true, data: items.map((i) => i.name), axisLabel: { ...axisLabel, color: INK.soft, width: labelWidth, overflow: "truncate" }, axisLine: { show: diverging, onZero: true, lineStyle: { color: INK.axis } }, axisTick: { show: false } },
    series: [{ type: "bar", barMaxWidth: 14, data: items.map((i) => ({ value: i.value, itemStyle: { color: i.color ?? color, borderRadius: i.value < 0 ? [3, 0, 0, 3] : [0, 3, 3, 0] }, label: { position: i.value < 0 ? "left" : "right" } })), label: { show: true, color: INK.soft, fontSize: 11, formatter: (p: { value: number }) => format(p.value) } }],
  };
}

export const barHeight = (n: number) => Math.max(96, n * 25 + 12);

/** Counts of adjoining intervals. `edges` has one entry more than each count list. */
export function histogram(edges: number[], series: { name: string; color: string; counts: number[] }[], { format = (v: number) => number(v, 3), name, mark }: { format?: Format; name?: string; mark?: { at: number; label: string } } = {}): EChartsCoreOption {
  const labels = edges.slice(0, -1).map((e, i) => `${format(e)} to ${format(edges[i + 1])}`);
  const markIndex = mark ? Math.max(0, edges.findIndex((e) => e > mark.at) - 1) : 0;
  return {
    grid: { left: 4, right: 12, top: series.length > 1 || mark ? 34 : 12, bottom: name ? 22 : 4, outerBoundsMode: "same", outerBoundsContain: "axisLabel" },
    legend: legend(series.length > 1),
    tooltip: { ...tooltip, trigger: "axis", axisPointer: { type: "shadow", shadowStyle: { color: "rgba(255,255,255,.04)" } }, formatter: (items: { dataIndex: number; color: string; seriesName: string; value: number }[]) => head(labels[items[0].dataIndex]) + items.map((i) => line(i.color, i.seriesName, count(i.value))).join("") },
    xAxis: { type: "category", data: edges.slice(0, -1).map((e) => format(e)), axisLabel, axisTick: { show: false }, axisLine: { lineStyle: { color: INK.axis } }, ...(name ? { name, ...axisName, nameGap: 26 } : {}) },
    yAxis: valueAxis(),
    series: series.map((s, i) => ({ name: s.name, type: "bar", data: s.counts, barCategoryGap: "8%", barGap: "0%", itemStyle: { color: s.color, borderRadius: [2, 2, 0, 0] },
      markLine: mark && i === 0 ? { symbol: "none", silent: true, lineStyle: { color: INK.soft, type: [6, 4], width: 1.5 }, label: { color: INK.soft, fontSize: 11, formatter: mark.label, position: "end" }, data: [{ xAxis: markIndex }] } : undefined })),
  };
}

const RAMP = ["#121c21", "#123846", "#15566a", "#1a7690", "#2597b5", "#38bdd8", "#86dcec"];

/** Share of each true class by predicted class. Rows are true labels. */
export function confusion(classes: string[], matrix: number[][], columns = classes): EChartsCoreOption {
  const totals = matrix.map((r) => r.reduce((a, b) => a + b, 0));
  const data = matrix.flatMap((row, y) => row.map((n, x) => [x, y, totals[y] ? n / totals[y] : 0, n]));
  const small = columns.length <= 10;
  return {
    grid: { left: 4, right: 8, top: 4, bottom: 24, outerBoundsMode: "same", outerBoundsContain: "axisLabel" },
    tooltip: { ...tooltip, formatter: (p: { value: number[] }) => head(`True ${classes[p.value[1]]}, predicted ${columns[p.value[0]]}`) + line(RAMP[5], "Rows", count(p.value[3])) + line("transparent", "Share of true class", percent(p.value[2], 2)) },
    xAxis: { type: "category", data: columns, axisLabel: { ...axisLabel, rotate: columns.length > 5 ? 40 : 0, hideOverlap: false, interval: 0 }, axisLine: { show: false }, axisTick: { show: false }, name: "Predicted class", ...axisName, nameGap: small ? 62 : 90 },
    yAxis: { type: "category", data: classes, inverse: true, axisLabel: { ...axisLabel, hideOverlap: false, interval: 0 }, axisLine: { show: false }, axisTick: { show: false } },
    visualMap: { show: false, min: 0, max: 1, dimension: 2, inRange: { color: RAMP } },
    series: [{ type: "heatmap", progressive: 0, data, itemStyle: { borderColor: INK.surface, borderWidth: 2, borderRadius: 2 }, emphasis: { itemStyle: { borderColor: INK.ink, borderWidth: 1 } },
      label: { show: small, fontSize: 11, formatter: (p: { value: number[] }) => (p.value[3] ? percent(p.value[2], 1) : "0"), rich: {} }, labelLayout: { hideOverlap: true } }],
  };
}

const DIVERGE = ["#d28e05", "#7d5a12", "#22292d", "#1a6f88", "#38bdd8"];

export function correlation(columns: string[], matrix: (number | null)[][]): EChartsCoreOption {
  return {
    grid: { left: 4, right: 8, top: 34, bottom: 4, outerBoundsMode: "same", outerBoundsContain: "axisLabel" },
    tooltip: { ...tooltip, formatter: (p: { value: number[] }) => `${head(`${columns[p.value[0]]} and ${columns[p.value[1]]}`)}${line("transparent", "Correlation", number(p.value[2], 3))}` },
    xAxis: { type: "category", data: columns, axisLabel: { ...axisLabel, rotate: 60, width: 110, overflow: "truncate", fontSize: 10 }, axisTick: { show: false }, axisLine: { show: false } },
    yAxis: { type: "category", data: columns, inverse: true, axisLabel: { ...axisLabel, width: 130, overflow: "truncate", fontSize: 10 }, axisTick: { show: false }, axisLine: { show: false } },
    visualMap: { min: -1, max: 1, calculable: false, orient: "horizontal", right: 0, top: 0, itemHeight: 120, itemWidth: 10, text: ["1", "−1"], textStyle: { color: INK.dim, fontSize: 11 }, inRange: { color: DIVERGE } },
    series: [{ type: "heatmap", progressive: 0, data: matrix.flatMap((row, y) => row.flatMap((v, x) => (v == null ? [] : [[x, y, v]]))), itemStyle: { borderColor: INK.surface, borderWidth: columns.length > 30 ? 0.5 : 1 } }],
  };
}

export function heat(rows: string[], columns: string[], matrix: number[][], { format = (v: number) => percent(v, 1), min = 0, max = 1 }: { format?: Format; min?: number; max?: number } = {}): EChartsCoreOption {
  return {
    grid: { left: 4, right: 8, top: 4, bottom: 4, outerBoundsMode: "same", outerBoundsContain: "axisLabel" },
    tooltip: { ...tooltip, formatter: (p: { value: number[] }) => head(`${rows[p.value[1]]} and ${columns[p.value[0]]}`) + line("transparent", "Value", format(p.value[2])) },
    xAxis: { type: "category", data: columns, axisLabel: { ...axisLabel, rotate: 35, width: 120, overflow: "truncate", interval: 0 }, axisTick: { show: false }, axisLine: { show: false } },
    yAxis: { type: "category", data: rows, inverse: true, axisLabel: { ...axisLabel, width: 150, overflow: "truncate", interval: 0 }, axisTick: { show: false }, axisLine: { show: false } },
    visualMap: { show: false, min, max, inRange: { color: RAMP } },
    series: [{ type: "heatmap", progressive: 0, data: matrix.flatMap((r, y) => r.map((v, x) => [x, y, v])), itemStyle: { borderColor: INK.surface, borderWidth: 2 }, label: { show: columns.length <= 12, fontSize: 11, formatter: (p: { value: number[] }) => format(p.value[2]) } }],
  };
}

export interface Curve {
  name: string;
  color: string;
  points: [number, number][];
}

/** Lines between two measured shares, for example precision against recall. */
export function curves(items: Curve[], xName: string, yName: string, diagonal = false): EChartsCoreOption {
  return {
    grid: { left: 24, right: 16, top: 32, bottom: 28, outerBoundsMode: "same", outerBoundsContain: "axisLabel" },
    legend: legend(items.length > 1),
    tooltip: { ...tooltip, trigger: "item", formatter: (p: { seriesName: string; color: string; value: number[] }) => line(p.color, p.seriesName, "") + line("transparent", xName, percent(p.value[0])) + line("transparent", yName, percent(p.value[1])) },
    xAxis: { ...valueAxis((v) => percent(v, 0)), min: 0, max: 1, interval: 0.2, splitNumber: 5, name: xName, ...axisName, nameGap: 28 },
    yAxis: { ...valueAxis((v) => percent(v, 0)), min: 0, max: 1, interval: 0.2, splitNumber: 5, name: yName, ...axisName, nameGap: 42 },
    series: [
      ...items.map((c) => ({ name: c.name, type: "line", data: c.points, showSymbol: c.points.length < 30, symbolSize: 5, lineStyle: { width: 2, color: c.color }, itemStyle: { color: c.color }, emphasis: { focus: "series" } })),
      ...(diagonal ? [{ name: "Perfect calibration", type: "line", data: [[0, 0], [1, 1]], showSymbol: false, silent: true, lineStyle: { width: 1.5, type: [6, 4], color: INK.dim }, itemStyle: { color: INK.dim } }] : []),
    ],
  };
}

export const byteAxis = (v: number) => bytes(v);
