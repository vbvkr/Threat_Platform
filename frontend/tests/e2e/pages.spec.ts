import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

import { read, recall, watch } from "./help";

const LISTS = ["/", "/datasets", "/analysis", "/captures", "/flows", "/training", "/experiments", "/comparison", "/models", "/explanations", "/anomalies", "/performance", "/monitoring", "/traffic", "/assets", "/topology", "/rules", "/rules/new", "/rule-testing", "/validation", "/alerts", "/hunting", "/correlation", "/timeline", "/investigations", "/incidents", "/history", "/reanalysis", "/reports", "/retention"];
const DETAILS = ["dataset", "analysis", "experiment", "model", "prediction", "capture", "replay", "flowRule", "windowRule", "validation", "investigation", "incident", "reanalysis"];
// Pages of records that the workflows do not remember: the first one of each list.
const FIRST = { flows: "/flows", alerts: "/alerts", detections: "/detections", assets: "/hosts", correlation: "/alert-groups", anomalies: "/anomalies" };
const pages = async () => {
  const first = await Promise.all(Object.entries(FIRST).map(async ([page, path]) => `/${page}/${(await read<{ items: { id: string }[] }>(`${path}?page_size=1`)).items[0].id}`));
  return [...LISTS, ...DETAILS.map((d) => recall()[d]).filter(Boolean), ...first];
};

for (const [name, width, height] of [["desktop", 1920, 1080], ["laptop", 1366, 768], ["narrow", 420, 860]] as const) {
  test(`Every page fits a ${name} screen and draws without errors`, async ({ page }) => {
    test.setTimeout(600_000);
    await page.setViewportSize({ width, height });
    const problems = watch(page);
    const wide: string[] = [];
    for (const path of await pages()) {
      await page.goto(path);
      await expect(page.locator("main h1"), path).toBeVisible();
      await page.waitForLoadState("networkidle");
      const extra = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      if (extra > 0) wide.push(`${path}: ${extra}px`);
    }
    expect(wide).toEqual([]);
    expect(problems).toEqual([]);
  });
}

test("Contrast, names and roles", async ({ page }) => {
  test.setTimeout(600_000);
  await page.emulateMedia({ reducedMotion: "reduce" });
  const found: string[] = [];
  for (const path of await pages()) {
    await page.goto(path);
    await expect(page.locator("main h1")).toBeVisible();
    await page.waitForLoadState("networkidle");
    const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    for (const v of violations) found.push(`${path} ${v.id} (${v.nodes.length}): ${v.nodes[0].target} ${v.nodes[0].failureSummary?.split("\n")[1]?.trim()}`);
  }
  expect(found).toEqual([]);
});

test("The keyboard reaches navigation, search and tables", async ({ page }) => {
  await page.goto("/alerts");
  await expect(page.getByRole("table", { name: "Alerts" }).getByRole("row").nth(1)).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.locator(":focus")).toHaveText(/skip/i);
  await page.keyboard.press("Control+k");
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.type("timeline");
  await page.keyboard.press("Enter");
  await page.waitForURL(/\/timeline/);
  await page.goto("/alerts");
  await page.getByRole("table", { name: "Alerts" }).getByRole("row").nth(1).focus();
  await page.keyboard.press("Enter");
  await page.waitForURL(/\/alerts\/.+/);
});

test("Errors are explained: backend away, unknown record, unknown page", async ({ page }) => {
  await page.goto("/alerts/00000000-0000-0000-0000-000000000000");
  await expect(page.getByText(/not found|does not exist/i).first()).toBeVisible();
  await page.goto("/no-such-page");
  await expect(page.getByText("This page does not exist")).toBeVisible();
  await page.route("**/api/v1/**", (route) => route.abort());
  await page.goto("/rules");
  await expect(page.getByRole("button", { name: /try again/i }).first()).toBeVisible({ timeout: 60_000 });
});
