// Opens pages in a real browser, saves screenshots and reports console errors, failed requests and sideways overflow.
// node tests/tools/look.mjs <folder> <width>x<height>[,full] <path>...   Paths without the first slash, "home" for the start page. Address: WEB_URL, default http://localhost:3100
import { mkdirSync } from "node:fs";
import { chromium } from "@playwright/test";

const [folder, size, ...paths] = process.argv.slice(2);
const [dimensions, full] = size.split(",");
const [width, height] = dimensions.split("x").map(Number);
mkdirSync(folder, { recursive: true });
const browser = await chromium.launch({ channel: "msedge" });
const page = await browser.newPage({ viewport: { width, height } });
let problems = [];
page.on("console", (m) => ["error", "warning"].includes(m.type()) && problems.push(`${m.type()}: ${m.text().slice(0, 400)}`));
page.on("pageerror", (e) => problems.push(`exception: ${e.message.slice(0, 400)}`));
page.on("response", (r) => r.status() >= 400 && problems.push(`${r.status()} ${r.url()}`));
for (const given of paths) {
  const path = `/${given === "home" ? "" : given.replace(/^\/+/, "")}`;
  problems = [];
  await page.goto((process.env.WEB_URL ?? "http://localhost:3100") + path, { waitUntil: "load", timeout: 90_000 });
  await page.waitForLoadState("networkidle").catch(() => {});
  await page.waitForTimeout(900);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  const name = `${path.replace(/[^a-z0-9]+/gi, "-").replace(/^-|-$/g, "").slice(0, 60) || "home"}-${width}.png`;
  await page.screenshot({ path: `${folder}/${name}`, fullPage: full === "full" });
  console.log(`${name}${overflow > 0 ? ` OVERFLOW ${overflow}px` : ""}${problems.length ? `\n  ${[...new Set(problems)].join("\n  ")}` : ""}`);
}
await browser.close();
