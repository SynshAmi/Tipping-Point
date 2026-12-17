import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const webDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const repoRoot = path.resolve(webDir, "..", "..");
const pyOut = path.join(webDir, "public", "py");
const tpOut = path.join(pyOut, "tippingpoint");
const wheelsDir = path.join(webDir, "public", "wheels");

fs.rmSync(pyOut, { recursive: true, force: true });
fs.mkdirSync(tpOut, { recursive: true });

const ENGINE_FILES = [
  "__init__.py",
  "config.py",
  "provider.py",
  "agents.py",
  "policies.py",
  "engine.py",
  "metrics.py",
];

const files = [];
for (const name of ENGINE_FILES) {
  const src = path.join(repoRoot, "tippingpoint", name);
  const dst = path.join(tpOut, name);
  fs.copyFileSync(src, dst);
  files.push(`tippingpoint/${name}`);
}

const liveSrc = path.join(repoRoot, "dashboard", "server", "live.py");
const liveDst = path.join(pyOut, "live.py");
fs.copyFileSync(liveSrc, liveDst);
files.push("live.py");

const wheels = fs.existsSync(wheelsDir)
  ? fs.readdirSync(wheelsDir).filter((f) => f.endsWith(".whl"))
  : [];
if (wheels.length !== 1) {
  throw new Error(`Expected exactly 1 wheel in ${wheelsDir}, found ${wheels.length}`);
}

fs.writeFileSync(
  path.join(pyOut, "manifest.json"),
  JSON.stringify({ wheel: wheels[0], files }, null, 2) + "\n",
);
console.log(`Synced ${files.length} engine files + ${wheels[0]} to public/py/`);
