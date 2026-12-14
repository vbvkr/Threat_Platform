import {
  Activity, Archive, BellRing, Boxes, BrainCircuit, ChartSpline, Crosshair, Database, FileBarChart, FileSearch, FlaskConical, GitCompareArrows, History, LayoutDashboard, Link2,
  ListFilter, ListTree, Microscope, Network, NotebookTabs, Package, Radio, ScanEye, ScrollText, Server, Siren, SlidersHorizontal, Table2, TestTubeDiagonal, Waypoints, type LucideIcon,
} from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  /** What the page is for; found by the search as well. */
  about: string;
}

export const NAVIGATION: { group: string; items: NavItem[] }[] = [
  { group: "Overview", items: [{ href: "/", label: "Command Centre", icon: LayoutDashboard, about: "Security overview dashboard" }] },
  {
    group: "Data and traffic",
    items: [
      { href: "/datasets", label: "Datasets", icon: Database, about: "Upload, inspect and check CSV and Parquet files" },
      { href: "/analysis", label: "File Analysis", icon: Table2, about: "Score CSV and Parquet files with a model" },
      { href: "/captures", label: "PCAP Analysis", icon: FileSearch, about: "Upload and analyse packet captures" },
      { href: "/flows", label: "Flow Inspector", icon: ListTree, about: "Search and inspect single network flows" },
    ],
  },
  {
    group: "ML intelligence",
    items: [
      { href: "/training", label: "Model Training", icon: BrainCircuit, about: "Configure and start training runs" },
      { href: "/experiments", label: "Experiments", icon: FlaskConical, about: "History of training runs, ensembles" },
      { href: "/comparison", label: "Model Comparison", icon: GitCompareArrows, about: "Compare models on the same rows" },
      { href: "/models", label: "Model Registry", icon: Package, about: "Versions, deployment and rollback" },
      { href: "/explanations", label: "Explainable AI", icon: ScanEye, about: "SHAP, LIME, permutation importance, disagreement" },
      { href: "/anomalies", label: "Anomalies", icon: Microscope, about: "Unusual flows and records" },
      { href: "/performance", label: "Model Performance", icon: ChartSpline, about: "How deployed models behave" },
    ],
  },
  {
    group: "Network operations",
    items: [
      { href: "/monitoring", label: "Live Monitoring", icon: Radio, about: "Live capture and replay sessions" },
      { href: "/traffic", label: "Network Traffic", icon: Activity, about: "Volume, protocols and busiest hosts" },
      { href: "/assets", label: "Asset Inventory", icon: Server, about: "Hosts seen in traffic" },
      { href: "/topology", label: "Topology", icon: Network, about: "Who talks to whom" },
    ],
  },
  {
    group: "Detection engineering",
    items: [
      { href: "/rules", label: "Detection Rules", icon: SlidersHorizontal, about: "Create, version and enable rules" },
      { href: "/rule-testing", label: "Rule Testing", icon: TestTubeDiagonal, about: "Dry-run rules on stored traffic" },
      { href: "/validation", label: "Validation Lab", icon: Crosshair, about: "Measure detection on labelled attacks" },
    ],
  },
  {
    group: "Security operations",
    items: [
      { href: "/alerts", label: "Alerts", icon: BellRing, about: "Triage alerts" },
      { href: "/hunting", label: "Threat Hunting", icon: ListFilter, about: "Search flows, detections, alerts and hosts" },
      { href: "/correlation", label: "Attack Correlation", icon: Waypoints, about: "Alerts grouped into related activity" },
      { href: "/timeline", label: "Threat Timeline", icon: History, about: "Everything that happened, in order" },
      { href: "/investigations", label: "Investigations", icon: NotebookTabs, about: "Analyst cases with evidence" },
      { href: "/incidents", label: "Incidents", icon: Siren, about: "Confirmed or suspected incidents" },
    ],
  },
  {
    group: "History and reporting",
    items: [
      { href: "/history", label: "Historical Analysis", icon: FileBarChart, about: "Trends and distributions over time" },
      { href: "/reanalysis", label: "Re-analysis", icon: Boxes, about: "Score earlier records with another model" },
      { href: "/reports", label: "Security Reports", icon: ScrollText, about: "PDF and CSV reports" },
      { href: "/retention", label: "Retention", icon: Archive, about: "Storage use and clean-up" },
    ],
  },
];

export const ALL_ITEMS = NAVIGATION.flatMap((g) => g.items.map((i) => ({ ...i, group: g.group })));
export const LINK_ICON = Link2;

export function currentItem(path: string) {
  if (path === "/") return ALL_ITEMS[0];
  return ALL_ITEMS.find((i) => i.href !== "/" && (path === i.href || path.startsWith(`${i.href}/`)))
    ?? (path.startsWith("/predictions") ? ALL_ITEMS.find((i) => i.href === "/explanations") : undefined);
}
