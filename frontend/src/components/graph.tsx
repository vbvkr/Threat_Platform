"use client";

import type { Core, ElementDefinition, StylesheetJson } from "cytoscape";
import { Maximize, Minus, Plus } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/display";
import { cn } from "@/lib/utils";

export interface GraphNodeView { id: string; label: string; color: string; size?: number; shape?: "ellipse" | "round-rectangle" | "diamond" | "hexagon" | "triangle"; ring?: string; /** The label appears only when the node is near the pointer or chosen. */ quiet?: boolean }
export interface GraphEdgeView { id: string; source: string; target: string; color?: string; width?: number; label?: string }

const STYLE: StylesheetJson = [
  { selector: "node", style: { "background-color": "data(color)", width: "data(size)", height: "data(size)", shape: "data(shape)" as never, label: "data(label)", color: "#a9b5bc", "font-family": "GeistMono, monospace", "font-size": 10, "text-valign": "bottom", "text-margin-y": 5, "text-outline-color": "#080d10", "text-outline-width": 2, "border-width": 2, "border-color": "data(ring)", "min-zoomed-font-size": 6, "text-wrap": "wrap" } },
  { selector: "edge", style: { width: "data(width)", "line-color": "data(color)", "target-arrow-color": "data(color)", "target-arrow-shape": "triangle", "arrow-scale": 0.8, "curve-style": "bezier", opacity: 0.75, label: "data(label)", color: "#8494a0", "font-size": 8, "font-family": "GeistSans, sans-serif", "text-rotation": "autorotate", "text-outline-color": "#080d10", "text-outline-width": 2, "min-zoomed-font-size": 8 } },
  { selector: "node[?quiet]", style: { label: "" } },
  { selector: "node.named, node[?quiet]:selected", style: { label: "data(label)" } },
  { selector: ".faded", style: { opacity: 0.18 } },
  { selector: "node:selected", style: { "border-color": "#38bdd8", "border-width": 4, color: "#e8edf0" } },
  { selector: "edge:selected", style: { "line-color": "#38bdd8", "target-arrow-color": "#38bdd8", opacity: 1 } },
];

/** Cytoscape.js, loaded only where a graph is shown. The caller limits the number of elements. */
export function Graph({ nodes, edges, onSelect, selected, label, className }: { nodes: GraphNodeView[]; edges: GraphEdgeView[]; onSelect?: (pick: { kind: "node" | "edge"; id: string } | null) => void; selected?: string; label: string; className?: string }) {
  const box = useRef<HTMLDivElement>(null);
  const core = useRef<Core | null>(null);
  const select = useRef(onSelect);
  const [ready, setReady] = useState(false);
  useEffect(() => { select.current = onSelect; }, [onSelect]);

  useEffect(() => {
    let closed = false;
    let observer: ResizeObserver | undefined;
    void import("cytoscape").then(({ default: cytoscape }) => {
      if (closed || !box.current) return;
      const cy = cytoscape({ container: box.current, style: STYLE, minZoom: 0.15, maxZoom: 3, boxSelectionEnabled: false });
      core.current = cy;
      cy.on("tap", (e) => {
        if (e.target === cy) return select.current?.(null);
        select.current?.({ kind: e.target.isNode() ? "node" : "edge", id: e.target.id() });
      });
      cy.on("mouseover", "node", (e) => { const near = e.target.closedNeighborhood(); cy.elements().not(near).addClass("faded"); near.addClass("named"); });
      cy.on("mouseout", "node", () => { cy.elements().removeClass("faded named"); });
      observer = new ResizeObserver(() => cy.resize());
      observer.observe(box.current);
      setReady(true);
    });
    return () => { closed = true; observer?.disconnect(); core.current?.destroy(); core.current = null; };
  }, []);

  const shape = JSON.stringify([nodes.map((n) => n.id), edges.map((e) => e.id)]);
  useEffect(() => {
    const cy = core.current;
    if (!ready || !cy) return;
    const elements: ElementDefinition[] = [
      ...nodes.map((n) => ({ group: "nodes" as const, data: { ...n, size: n.size ?? 22, shape: n.shape ?? "ellipse", ring: n.ring ?? "#080d10" } })),
      ...edges.map((e) => ({ group: "edges" as const, data: { ...e, color: e.color ?? "#33444d", width: e.width ?? 1.5, label: e.label ?? "" } })),
    ];
    cy.elements().remove();
    cy.add(elements);
    cy.layout({ name: "cose", randomize: true, nodeRepulsion: () => 14000, idealEdgeLength: () => 90, nodeOverlap: 24, gravity: 0.4, padding: 36, numIter: nodes.length > 200 ? 400 : 1000 } as never).run();
    // Positions stay while only the choice changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, shape]);

  useEffect(() => {
    const cy = core.current;
    if (!ready || !cy) return;
    cy.$(":selected").unselect();
    if (selected) cy.getElementById(selected).select();
  }, [ready, selected, shape]);

  const zoom = (f: number) => { const cy = core.current; cy?.zoom({ level: cy.zoom() * f, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } }); };
  return (
    <div className={cn("relative overflow-hidden bg-base", className)}>
      {!ready && <Skeleton className="absolute inset-3" />}
      <div ref={box} role="img" aria-label={label} className="h-full w-full" />
      <div className="absolute right-3 top-3 flex flex-col gap-1">
        <Button size="icon-sm" aria-label="Zoom in" onClick={() => zoom(1.3)}><Plus /></Button><Button size="icon-sm" aria-label="Zoom out" onClick={() => zoom(0.77)}><Minus /></Button><Button size="icon-sm" aria-label="Show the whole graph" onClick={() => core.current?.fit(undefined, 36)}><Maximize /></Button>
      </div>
    </div>
  );
}
