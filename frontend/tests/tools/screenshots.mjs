// Saves the pictures of docs/screenshots. Start first: node tests/run.mjs --keep --serve (after a test run, whose records are shown).
import { mkdirSync, readFileSync } from "node:fs";
import { chromium } from "@playwright/test";

const s = JSON.parse(readFileSync("test-results/state.json", "utf8"));
const folder = "../docs/screenshots";
mkdirSync(folder, { recursive: true });
const host = (await (await fetch("http://127.0.0.1:8100/api/v1/hosts?address=10.20.0.66")).json()).items[0].id;
const PAGES = {
  "01-command-centre": "/", "02-dataset-profile": s.dataset, "03-file-analysis-evaluation": `${s.analysis}?tab=evaluation`, "04-model-training": "/training", "05-training-run": s.experiment, "06-model-comparison": "/comparison",
  "07-model-registry": "/models", "08-prediction-explanation": s.prediction, "09-global-explanations": "/explanations", "10-anomalies": "/anomalies", "11-pcap-analysis": s.capture, "12-live-monitoring": "/monitoring", "13-network-traffic": "/traffic",
  "14-host": `/assets/${host}`, "15-topology": "/topology", "16-rule": s.windowRule, "17-rule-builder": "/rules/new", "18-validation-result": s.validation, "19-alerts": "/alerts", "20-correlation": "/correlation",
  "21-threat-hunting": `/hunting?entity=flows&q=${encodeURIComponent('{"field":"dst_port","op":"eq","value":22}')}`, "22-connections": `/hunting?kind=host&id=${host}`, "23-timeline": "/timeline", "24-investigation": s.investigation, "25-incident": s.incident,
  "26-history": "/history", "27-reanalysis": s.reanalysis, "28-reports": "/reports", "29-retention": "/retention",
};
const browser = await chromium.launch({ channel: "msedge" });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
for (const [name, path] of Object.entries(PAGES)) {
  await page.goto(`http://localhost:3100${path}`);
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(1200);
  await page.screenshot({ path: `${folder}/${name}.png` });
}
await page.setViewportSize({ width: 420, height: 860 });
await page.goto("http://localhost:3100/");
await page.waitForLoadState("networkidle");
await page.waitForTimeout(1000);
await page.screenshot({ path: `${folder}/30-narrow-screen.png` });
await browser.close();
