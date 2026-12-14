// Browser tests on a separate copy of the platform: node tests/run.mjs [--keep] [--serve] [playwright arguments]
// Starts the API on a fresh sandbox database and the built frontend, runs the workflows, restarts both and checks that everything is still there.
// --keep uses the existing sandbox. --serve only starts both and waits. The real data is never touched.
import { spawn } from "node:child_process";
import { mkdirSync, openSync, rmSync } from "node:fs";
import { resolve } from "node:path";

const root = resolve(import.meta.dirname, "../..");
const API = "http://127.0.0.1:8100";
const WEB = "http://localhost:3100";
const args = process.argv.slice(2);
const keep = args.includes("--keep");
const extra = args.filter((a) => a !== "--keep" && a !== "--serve");
let running = [];

mkdirSync(resolve(root, "frontend/test-results"), { recursive: true });
const log = openSync(resolve(root, "frontend/test-results/servers.log"), "w");
const start = (command, list, cwd, env = {}) => {
  const child = spawn(command, list, { cwd, env: { ...process.env, ...env }, stdio: ["ignore", log, log] });
  running.push(child);
  return child;
};
const stop = async () => {
  await Promise.all(running.map((c) => new Promise((done) => { if (c.exitCode !== null) return done(); c.once("exit", done); c.kill(); })));
  running = [];
};
const ready = async (url, child) => {
  for (let i = 0; i < 180; i++) {
    if (child.exitCode !== null) throw new Error(`The server for ${url} stopped with code ${child.exitCode}. See frontend/test-results/servers.log.`);
    try { if ((await fetch(url)).ok) return; } catch { /* not yet */ }
    await new Promise((r) => setTimeout(r, 1000));
  }
  throw new Error(`${url} did not answer within three minutes.`);
};
const serve = async (fresh) => {
  for (const url of [API, WEB]) if (await fetch(url).then(() => true, () => false)) throw new Error(`Another program already uses ${url}. Stop it first.`);
  const api = start(resolve(root, ".venv/Scripts/python.exe"), ["-m", "app.sandbox", "serve", ...(fresh ? [] : ["--keep"])], resolve(root, "backend"));
  const web = start(process.execPath, ["node_modules/next/dist/bin/next", "start", "-H", "localhost", "-p", "3100"], resolve(root, "frontend"), { API_URL: API });
  await ready(`${API}/api/v1/retention/policies`, api);
  await ready(WEB, web);
};
const test = (project) => new Promise((done) => {
  const child = spawn(process.execPath, ["node_modules/@playwright/test/cli.js", "test", `--project=${project}`, ...extra], { cwd: resolve(root, "frontend"), stdio: "inherit", env: { ...process.env, E2E_REPORT: project } });
  child.once("exit", done);
});

process.on("SIGINT", async () => { await stop(); process.exit(130); });
if (!keep) rmSync(resolve(root, "frontend/test-results/state.json"), { force: true });
let code = 1;
try {
  await serve(!keep);
  if (args.includes("--serve")) {
    console.log(`Ready: ${WEB} on the sandbox API ${API}. Press Ctrl+C to stop.`);
    await new Promise(() => {});
  }
  code = (await test("workflows")) || (await test("pages"));
  if (!code) {
    console.log("\nStopping and starting the platform again");
    await stop();
    await serve(false);
    code = await test("after-restart");
  }
} catch (error) {
  console.error(error.message);
} finally {
  await stop();
}
process.exitCode = code;
