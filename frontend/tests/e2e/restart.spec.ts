import { expect, test } from "@playwright/test";

import { read, recall, watch } from "./help";

const NAMES = ["dataset", "analysis", "experiment", "model", "prediction", "capture", "replay", "flowRule", "windowRule", "validation", "investigation", "incident", "reanalysis"];

test("N. Everything is still there after a restart", async ({ page }) => {
  const problems = watch(page);
  const missing: string[] = [];
  page.on("response", (r) => { if (r.status() === 404) missing.push(r.url()); });
  const state = recall();
  for (const name of NAMES) {
    expect(state[name], `${name} was created before the restart`).toBeTruthy();
    await page.goto(state[name]);
    await page.waitForLoadState("networkidle");
    await expect(page.locator("main h1")).toBeVisible();
  }
  await page.goto(state.incident);
  await expect(page.getByText("The scan came from an approved inventory tool.")).toBeVisible();
  await page.goto(state.investigation);
  await expect(page.getByText(/analyst-notes.txt/).first()).toBeVisible();
  await page.goto(state.flowRule);
  await expect(page.getByText("Enabled", { exact: true }).first()).toBeVisible();
  expect((await read<{ total: number }>("/reports")).total).toBeGreaterThanOrEqual(3);
  expect((await read<{ items: { name: string }[] }>("/hunting/saved-searches")).items.map((s) => s.name)).toContain("SSH sessions");
  expect(missing).toEqual([]);
  expect(problems).toEqual([]);
});
