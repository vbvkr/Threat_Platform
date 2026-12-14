import { expect, test } from "@playwright/test";

import { button, choose, condition, DEMO, dialog, openFirst, read, recall, remember, saved, tab, watch } from "./help";

// The workflows A to M of the mid-term specification, in the order an analyst would meet them. N is in restart.spec.ts.
let problems: string[] = [];
test.beforeEach(({ page }) => { problems = watch(page); });
test.afterEach(() => { expect(problems).toEqual([]); });

test("A. CSV and Parquet files: inspect, check the schema, score, export", async ({ page }) => {
  await page.goto("/datasets");
  await page.locator('input[type="file"]').setInputFiles(`${DEMO}/incompatible-schema.csv`);
  await button(page, "Upload and analyse").click();
  await page.waitForURL(/\/datasets\/.+/);
  await tab(page, "Model compatibility");
  await button(page, "Check compatibility").click();
  await expect(page.getByText("Not compatible").first()).toBeVisible();
  await expect(page.getByText("Missing columns").first()).toBeVisible();

  await page.goto("/datasets");
  await page.locator('input[type="file"]').setInputFiles(`${DEMO}/cic-demo-labelled.csv`);
  await button(page, "Upload and analyse").click();
  await page.waitForURL(/\/datasets\/.+/);
  await expect(page.getByText("Class distribution")).toBeVisible({ timeout: 90_000 });
  remember({ dataset: new URL(page.url()).pathname });
  await tab(page, "Preview");
  await expect(page.getByRole("table").first()).toBeVisible();

  await page.goto("/datasets");
  await page.locator('input[type="file"]').setInputFiles(`${DEMO}/cic-demo-labelled.parquet`);
  await button(page, "Upload and analyse").click();
  await page.waitForURL(/\/datasets\/.+/);
  await expect(page.getByText("Class distribution")).toBeVisible({ timeout: 90_000 });

  // The same file a second time is refused and leads to the stored one.
  await page.goto("/datasets");
  await page.locator('input[type="file"]').setInputFiles(`${DEMO}/cic-demo-labelled.csv`);
  await button(page, "Upload and analyse").click();
  await page.getByRole("link", { name: "Open the stored record" }).click();
  await page.waitForURL(`**${recall().dataset}`);

  await button(page, "Score with a model").first().click();
  await choose(page, dialog(page).getByLabel("Label column"), "ClassLabel");
  await button(dialog(page), "Start scoring").click();
  await page.waitForURL(/\/analysis\/.+/);
  await expect(page.getByText("Predicted attacks")).toBeVisible({ timeout: 120_000 });
  await expect(page.getByText("Accuracy", { exact: true })).toBeVisible();
  remember({ analysis: new URL(page.url()).pathname });
  const file = page.waitForEvent("download");
  await button(page, "All predictions as CSV").click();
  const text = await saved(file, "csv");
  expect(text.split("\n").length).toBeGreaterThan(2000);
});

test("B. Train a classifier, follow it, evaluate it, register it", async ({ page }) => {
  await page.goto("/training");
  await page.getByLabel("Rows used").fill("20000");
  await page.getByLabel("Run name").fill("e2e-lightgbm");
  await button(page, "Start training").click();
  await page.waitForURL(/\/experiments\/.+/);
  await expect(page.getByText("Fitting time")).toBeVisible({ timeout: 220_000 });
  remember({ experiment: new URL(page.url()).pathname });
  await tab(page, "Log");
  await expect(page.locator("pre").first()).not.toBeEmpty();
  await page.getByRole("link", { name: /Open the model|Model/ }).last().click();
  await page.waitForURL(/\/models\/.+/);
  await button(page, "Register").click();
  await expect(page.getByText("Model registered")).toBeVisible();
  await expect(button(page, "Register")).toBeHidden();
  remember({ model: new URL(page.url()).pathname });
});

test("C. Explain one prediction with SHAP and LIME", async ({ page }) => {
  await page.goto(`${recall().analysis}?tab=rows&predicted=DoS`);
  await openFirst(page, "Scored rows");
  await page.waitForURL(/\/predictions\/.+/);
  await button(page, "Explain with SHAP").click();
  await expect(page.getByText(/Calculated in/)).toBeVisible({ timeout: 90_000 });
  await page.getByRole("radio", { name: "LIME" }).or(button(page, "LIME")).first().click();
  await button(page, "Explain with LIME").click();
  await expect(page.getByText(/Calculated in/)).toBeVisible({ timeout: 90_000 });
  remember({ prediction: new URL(page.url()).pathname });
});

test("D. Upload a capture, read its flows and detections, open an investigation", async ({ page }) => {
  await page.goto("/captures");
  await page.locator('input[type="file"]').setInputFiles(`${DEMO}/generated-office-traffic.pcap`);
  await button(page, /Upload/).last().click();
  await page.waitForURL(/\/captures\/.+/);
  await expect(page.getByText("Busiest addresses")).toBeVisible({ timeout: 180_000 });
  const path = new URL(page.url()).pathname;
  remember({ capture: path });
  const stored = await read<{ total: number }>(`/flows?capture_id=${path.split("/").pop()}&page_size=1`);
  expect(stored.total).toBe(956);
  await tab(page, "Detections");
  await openFirst(page, "Detections");
  await page.waitForURL(/\/detections\/.+/);
  await expect(page.getByText("Evidence", { exact: true }).first()).toBeVisible();
  await page.goto(`${path}?tab=flows&predicted=Botnet`);
  await openFirst(page, "Flows");
  await page.waitForURL(/\/flows\/\d+/);
  await button(page, "Investigate").click();
  await dialog(page).getByLabel("Title").fill("Regular contact with an outside address");
  await button(dialog(page), "Open investigation").click();
  await page.waitForURL(/\/investigations\/.+/);
  await expect(page.getByRole("heading", { name: "Regular contact with an outside address" })).toBeVisible();
});

test("E. Live monitoring says truthfully whether it is available", async ({ page }) => {
  const interfaces = await read<{ capture_available: boolean }[]>("/monitoring/interfaces");
  await page.goto("/monitoring");
  if (!interfaces.some((i) => i.capture_available)) await expect(page.getByText("Live capture needs the Npcap driver")).toBeVisible();
  else await expect(button(page, "Start monitoring")).toBeVisible();
});

test("F. Replay a stored capture without creating alerts", async ({ page }) => {
  const before = (await read<{ total: number }>("/alerts?page_size=1")).total;
  await page.goto("/monitoring");
  await choose(page, page.getByRole("combobox", { name: /^Capture/ }), /generated-office-traffic/);
  await button(page, "Start the replay").click();
  await page.waitForURL(/\/monitoring\/.+/);
  await expect(page.getByText("Completed", { exact: true }).first()).toBeVisible({ timeout: 180_000 });
  const id = new URL(page.url()).pathname.split("/").pop();
  expect((await read<{ total: number }>(`/flows?session_id=${id}&page_size=1`)).total).toBe(956);
  expect((await read<{ total: number }>("/alerts?page_size=1")).total).toBe(before);
  remember({ replay: `/monitoring/${id}` });
});

test("G. Build a flow rule, test it without alerts, enable it", async ({ page }) => {
  await page.goto("/rules/new");
  await condition(page, page.locator("main"), 0, "dst_port", null, "22");
  await condition(page, page.locator("main"), 1, "src_ip", /network/, "10.20.0.64/26");
  await page.getByLabel(/^Name/).fill("SSH from the guest range");
  await button(page, "Save as draft").click();
  await page.waitForURL(/\/rules\/[0-9a-f-]{36}/);
  remember({ flowRule: new URL(page.url()).pathname });
  const before = (await read<{ total: number }>("/alerts?page_size=1")).total;
  await page.getByRole("link", { name: "Test", exact: true }).click();
  await page.waitForURL(/\/rule-testing/);
  await button(page, "Run the test").click();
  await expect(page.getByRole("table", { name: "Results per candidate" })).toContainText("60", { timeout: 60_000 });
  expect((await read<{ total: number }>("/alerts?page_size=1")).total).toBe(before);
  await page.goto(recall().flowRule);
  await button(page, "Enable").click();
  await button(page.getByRole("alertdialog").or(dialog(page)), "Enable rule").click();
  await expect(page.getByText("Enabled", { exact: true }).first()).toBeVisible();
});

test("H. Build a window rule and check it on stored traffic", async ({ page }) => {
  await page.goto("/rules/new");
  await page.getByText("Group of flows in time").click();
  await button(page, "Example: flows in time").click();
  await page.getByLabel(/^Name/).fill("Many connections in a window");
  await button(page, "Save as draft").click();
  await page.waitForURL(/\/rules\/[0-9a-f-]{36}/);
  remember({ windowRule: new URL(page.url()).pathname });
  await page.getByRole("link", { name: "Test", exact: true }).click();
  await button(page, "Run the test").click();
  await expect(page.getByRole("table", { name: "Results per candidate" })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByRole("table", { name: "Matching windows" })).toBeVisible();
});

test("I. Validate against labelled rows and create the report", async ({ page }) => {
  await page.goto("/validation");
  await page.getByLabel(/^Name/).fill("Labelled rows check");
  await button(page, "Start the validation").click();
  await page.waitForURL(/\/validation\/.+/);
  await expect(page.getByText("Attack or normal")).toBeVisible({ timeout: 180_000 });
  remember({ validation: new URL(page.url()).pathname });
  await button(page, "Report").click();
  const file = page.waitForEvent("download");
  await page.getByRole("menuitem", { name: "PDF document" }).click();
  await saved(file, "pdf");
});

test("J. Search, save the search, look at the connections", async ({ page }) => {
  await page.goto("/hunting");
  await condition(page, page.locator("main"), 0, "dst_port", null, "22");
  await button(page, "Search").click();
  const found = await read<{ total: number }>("/flows?port=22&page_size=1");
  await expect(page.getByText(new RegExp(`of ${found.total} flows`))).toBeVisible();
  await button(page, "Save").click();
  await dialog(page).getByLabel(/^Name/).fill("SSH sessions");
  await button(dialog(page), "Save").click();
  await expect(page.getByText("Search saved")).toBeVisible();
  const file = page.waitForEvent("download");
  await button(page, "CSV").click();
  expect(await saved(file, "csv")).toContain("10.20.0.30");
  await tab(page, "Saved searches");
  await expect(page.getByRole("table", { name: "Saved searches" })).toContainText("SSH sessions");
  const host = await read<{ items: { id: number }[] }>("/hosts?address=10.20.0.30");
  await page.goto(`/hunting?kind=host&id=${host.items[0].id}`);
  await expect(page.getByText(/records, .* relations/)).toBeVisible();
  await page.getByRole("button", { name: "Host 10.20.0.30" }).click();
  await expect(page.getByRole("link", { name: "Open", exact: true })).toBeVisible();
});

test("K. Alert, investigation, evidence, incident, resolution", async ({ page }) => {
  await page.goto("/alerts?source=behaviour");
  await openFirst(page, "Alerts");
  await page.waitForURL(/\/alerts\/.+/);
  await button(page, "Investigate").click();
  await dialog(page).getByLabel("Title").fill("Scan inside the office network");
  await button(dialog(page), "Open investigation").click();
  await page.waitForURL(/\/investigations\/.+/);
  const path = new URL(page.url()).pathname;
  remember({ investigation: path });
  await button(page, "Start work").click();
  await expect(page.getByText("In progress", { exact: true }).first()).toBeVisible();
  await page.getByLabel("New note").fill("The source has no name in DNS.");
  await button(page, "Add note").click();
  await expect(page.getByText("The source has no name in DNS.")).toBeVisible();
  await button(page, "Finding").click();
  await dialog(page).getByLabel(/^Finding/).fill("Closed ports answered with a reset");
  await button(dialog(page), "Add finding").click();
  await expect(page.getByText("Closed ports answered with a reset")).toBeVisible();
  await button(page, "Attach a file").click();
  await dialog(page).locator('input[type="file"]').setInputFiles({ name: "analyst-notes.txt", mimeType: "text/plain", buffer: Buffer.from("Checked by the test run.") });
  await button(dialog(page), "Attach").click();
  await expect(page.getByText(/analyst-notes.txt/).first()).toBeVisible();
  await button(page, "Check").click();
  await expect(page.getByText("The file is unchanged")).toBeVisible();
  await button(page, "Escalate").click();
  await dialog(page).getByLabel(/^Title/).fill("Internal scan");
  await button(dialog(page), "Create").click();
  await page.waitForURL(/\/incidents\/.+/);
  remember({ incident: new URL(page.url()).pathname });
  await expect(page.getByRole("link", { name: /Scan inside the office network/ })).toBeVisible();
  await button(page, "Resolve").click();
  await expect(button(dialog(page), "Resolve")).toBeDisabled();
  await dialog(page).getByRole("textbox").fill("The scan came from an approved inventory tool.");
  await button(dialog(page), "Resolve").click();
  await expect(page.getByText("The scan came from an approved inventory tool.")).toBeVisible();
  await expect(page.getByText("Resolved", { exact: true }).first()).toBeVisible();
});

test("L. Score a stored capture with another model and compare", async ({ page }) => {
  await page.goto(`/reanalysis?capture=${recall().capture.split("/").pop()}`);
  await choose(page, dialog(page).getByRole("combobox", { name: "Model" }), /random-forest-class-capture/);
  await button(dialog(page), "Start").click();
  await page.waitForURL(/\/reanalysis\/.+/);
  await expect(page.getByText("Changed predictions").first()).toBeVisible({ timeout: 120_000 });
  remember({ reanalysis: new URL(page.url()).pathname });
  const id = new URL(page.url()).pathname.split("/").pop();
  const stored = await read<{ comparison: { compared_records: number; changed: number } }>(`/historical-analyses/${id}`);
  expect(stored.comparison.compared_records).toBe(956);
  expect((await read<{ total: number }>(`/historical-analyses/${id}/changes`)).total).toBe(stored.comparison.changed);
});

test("M. PDF and CSV reports", async ({ page }) => {
  await page.goto("/reports");
  for (const format of ["PDF", "CSV"] as const) {
    await button(page, "New report").click();
    await choose(page, dialog(page).getByRole("combobox", { name: "Report" }), "Incident");
    await choose(page, dialog(page).getByRole("combobox", { name: "Incident" }), /Internal scan/);
    await page.getByRole("radio", { name: format }).or(button(dialog(page), format)).first().click();
    await button(dialog(page), "Create report").click();
    await expect(dialog(page)).toBeHidden();
    const file = page.waitForEvent("download");
    await button(page.getByRole("table", { name: "Created reports" }).getByRole("row").nth(1), "Save").click();
    await saved(file, format.toLowerCase() as "pdf");
  }
});
