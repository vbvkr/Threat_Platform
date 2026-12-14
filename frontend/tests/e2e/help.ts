import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, type Download, type Locator, type Page } from "@playwright/test";

export const DEMO = resolve(import.meta.dirname, "../../../demo");
export const API = process.env.API_URL ?? "http://127.0.0.1:8100";
const STATE = resolve(import.meta.dirname, "../../test-results/state.json");

/** Addresses of created records, read again after the restart. */
export function remember(values: Record<string, string>) {
  mkdirSync(resolve(STATE, ".."), { recursive: true });
  writeFileSync(STATE, JSON.stringify({ ...recall(), ...values }, null, 2));
}
export const recall = (): Record<string, string> => (existsSync(STATE) ? JSON.parse(readFileSync(STATE, "utf8")) : {});

/** Collects everything that must not happen on any page. */
export function watch(page: Page) {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(`exception on ${page.url()}: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error" && !m.text().startsWith("Failed to load resource")) problems.push(`console on ${page.url()}: ${m.text().slice(0, 300)}`); });
  page.on("response", (r) => { if (r.status() >= 500) problems.push(`${r.status()} ${r.url()}`); });
  return problems;
}

export const button = (scope: Page | Locator, name: string | RegExp) => scope.getByRole("button", { name, exact: typeof name === "string" });
export const tab = (page: Page, name: string) => page.getByRole("tab", { name }).click();
export const dialog = (page: Page) => page.getByRole("dialog");

/** Opens the first record of a table. Rows are placeholders until the table is no longer busy. */
export async function openFirst(page: Page, name: string) {
  await page.getByRole("table", { name }).and(page.locator('[aria-busy="false"]')).getByRole("row").nth(1).click();
}

export async function choose(page: Page, field: Locator, option: string | RegExp) {
  await field.click();
  await page.getByRole("option", { name: option }).first().click();
}

/** Adds one condition to a condition builder. */
export async function condition(page: Page, scope: Locator, n: number, field: string, comparison: string | RegExp | null, value: string) {
  await button(scope, "Condition").first().click();
  await scope.getByRole("button", { name: /^Field/ }).nth(n).click();
  await page.getByPlaceholder("Find a field").fill(field);
  await page.getByPlaceholder("Find a field").press("Enter");
  if (comparison) await choose(page, scope.getByRole("combobox", { name: "Comparison" }).nth(n), comparison);
  await scope.getByRole("textbox", { name: "Value" }).nth(n).fill(value);
}

export async function saved(download: Promise<Download>, type: "pdf" | "csv") {
  const file = await download;
  expect(file.suggestedFilename()).toMatch(new RegExp(`\\.${type}$`));
  const content = readFileSync(await file.path());
  expect(content.length).toBeGreaterThan(200);
  if (type === "pdf") expect(content.subarray(0, 5).toString()).toBe("%PDF-");
  return content.toString("utf8");
}

/** Reads the real API, to compare it with what the page shows. */
export async function read<T>(path: string): Promise<T> {
  const response = await fetch(`${API}/api/v1${path}`);
  expect(response.ok, `${path} answered ${response.status}`).toBeTruthy();
  return response.json() as Promise<T>;
}
