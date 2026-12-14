// Measures the running platform: node tests/tools/measure.mjs. Addresses: WEB_URL and API_URL. Prints medians of five calls and page load times.
import { chromium } from "@playwright/test";

const API = process.env.API_URL ?? "http://127.0.0.1:8000";
const WEB = process.env.WEB_URL ?? "http://127.0.0.1:3000";
const median = (v) => v.sort((a, b) => a - b)[Math.floor(v.length / 2)];
for (const path of ["analytics/overview", "analytics/trends?interval=auto", "flows?page_size=25", "alerts?page_size=25", "hosts?page_size=25", "topology", "timeline?page_size=50", "datasets?page_size=25", "ml/models?page_size=25"]) {
  const context = path === "topology" ? `?capture_id=${(await (await fetch(`${API}/api/v1/captures`)).json()).items[0]?.id}` : "";
  const times = [];
  let status;
  for (let i = 0; i < 5; i++) { const t = performance.now(); const r = await fetch(`${API}/api/v1/${path}${context}`); await r.arrayBuffer(); status = r.status; times.push(performance.now() - t); }
  console.log(`API  ${path.padEnd(34)} ${status}  ${median(times).toFixed(0)} ms`);
}
const browser = await chromium.launch({ channel: "msedge" });
for (const path of ["/", "/alerts", "/flows", "/topology", "/explanations", "/hunting"]) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  let sent = 0;
  const client = await context.newCDPSession(page);
  await client.send("Network.enable");
  client.on("Network.loadingFinished", (e) => { sent += e.encodedDataLength; });
  const t = performance.now();
  await page.goto(WEB + path);
  await page.waitForLoadState("networkidle");
  const { paint, heap } = await page.evaluate(() => ({ paint: performance.getEntriesByName("first-contentful-paint")[0]?.startTime, heap: performance.memory?.usedJSHeapSize }));
  console.log(`Page ${path.padEnd(34)} first paint ${paint?.toFixed(0)} ms, all data ${(performance.now() - t - 500).toFixed(0)} ms, ${(sent / 1024).toFixed(0)} KB sent, ${(heap / 1048576).toFixed(0)} MB script memory`);
  await context.close();
}
await browser.close();
