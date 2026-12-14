// Builds the public demonstration as static files into frontend/out: node online-demo/build.mjs
// Meant for GitHub Actions. It overwrites .next and changes the record pages while it runs, so use a separate copy on your own computer.
import { spawnSync } from "node:child_process";
import { mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync, existsSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { gunzipSync } from "node:zlib";

const web = resolve(import.meta.dirname, "..");
const { pages, files } = JSON.parse(gunzipSync(readFileSync(resolve(import.meta.dirname, "recording.json.gz"))));
const recorded = resolve(web, "public/recorded");

rmSync(recorded, { recursive: true, force: true });
for (const [name, body] of Object.entries(files)) {
  const file = resolve(recorded, name);
  mkdirSync(dirname(file), { recursive: true });
  writeFileSync(file, JSON.stringify(body));
}

// A static site needs the list of records. The normal build must not have it, because its pages are made on request.
const app = resolve(web, "src/app");
const changed = new Map();
let code = 1;
try {
  for (const section of readdirSync(app)) {
    const page = resolve(app, section, "[id]/page.tsx");
    if (!existsSync(page)) continue;
    const ids = pages[section];
    if (!ids) throw new Error(`The recording has no list of records for /${section}/[id].`);
    const original = readFileSync(page, "utf8");
    const [, name, from] = /^export \{ (\w+) as default \} from "([^"]+)";\s*$/.exec(original) ?? [];
    if (!name) throw new Error(`${page} has an unexpected form. Adapt online-demo/build.mjs.`);
    changed.set(page, original);
    // Next.js ignores the list of records when the page itself is a client component, so the component is wrapped.
    // It also refuses an empty list. The placeholder page then explains that the record is not part of the demonstration.
    writeFileSync(page, `import { ${name} } from "${from}";\n\nexport const dynamicParams = false;\nexport const generateStaticParams = () => ${JSON.stringify((ids.length ? ids : ["none"]).map((id) => ({ id })))};\n\nexport default function Page() {\n  return <${name} />;\n}\n`);
  }
  const env = { ...process.env, NEXT_PUBLIC_ONLINE_DEMO: "1", NEXT_PUBLIC_BASE_PATH: process.env.NEXT_PUBLIC_BASE_PATH ?? "/Threat_Platform" };
  code = spawnSync(process.execPath, ["node_modules/next/dist/bin/next", "build"], { cwd: web, stdio: "inherit", env }).status ?? 1;
} finally {
  for (const [page, text] of changed) writeFileSync(page, text);
  rmSync(recorded, { recursive: true, force: true });
}
if (!code) writeFileSync(resolve(web, "out/.nojekyll"), "");
process.exitCode = code;
