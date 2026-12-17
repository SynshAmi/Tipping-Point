import workerSessionCode from "./worker_session.py?raw";

const PYODIDE_INDEX = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
const MAX_LAG_MS = 1000;

interface Manifest {
  wheel: string;
  files: string[];
}

interface PyodideRuntime {
  loadPackage: (pkg: string | string[]) => Promise<void>;
  runPython: (code: string) => unknown;
  globals: {
    get: (name: string) => (...args: unknown[]) => unknown;
  };
  FS: {
    mkdirTree: (path: string) => void;
    writeFile: (path: string, data: string) => void;
  };
}

let pyodide: PyodideRuntime | null = null;
let initFn: ((replay: string | null) => string) | null = null;
let cmdFn: ((raw: string) => string) | null = null;
let stepFn: (() => string) | null = null;
let statusFn: (() => string) | null = null;

let timer = 0;
let nextTickAt = 0;
let slowStreak = 0;
let isBehind = false;

function progress(pct: number, label: string, downloading: boolean) {
  self.postMessage({ type: "loading", progress: pct, label, downloading });
}

async function isPyodideCached(): Promise<boolean> {
  try {
    return Boolean(await caches.match(`${PYODIDE_INDEX}pyodide.mjs`));
  } catch {
    return false;
  }
}

async function boot(search: string) {
  try {
    if (initFn) {
      if (timer) {
        clearTimeout(timer);
        timer = 0;
      }
      slowStreak = 0;
      setBehind(false, 5);
      const replay = new URLSearchParams(search).get("replay");
      const messages = JSON.parse(initFn(replay ?? ""));
      self.postMessage({ type: "batch", messages });
      return;
    }

    const downloading = !(await isPyodideCached());
    progress(10, "Loading Python runtime", downloading);
    const mod = (await import(/* @vite-ignore */ `${PYODIDE_INDEX}pyodide.mjs`)) as {
      loadPyodide: (opts: { indexURL: string }) => Promise<PyodideRuntime>;
    };
    pyodide = await mod.loadPyodide({ indexURL: PYODIDE_INDEX });

    progress(45, "Loading NumPy", downloading);
    await pyodide.loadPackage("numpy");

    progress(70, "Loading simulation engine", downloading);
    const origin = self.location.origin;
    const manifest: Manifest = await fetch(`${origin}/py/manifest.json`).then((r) => {
      if (!r.ok) throw new Error(`manifest.json: ${r.status}`);
      return r.json();
    });
    await pyodide.loadPackage(`${origin}/wheels/${manifest.wheel}`);

    pyodide.FS.mkdirTree("/sim/tippingpoint");
    await Promise.all(
      manifest.files.map(async (rel) => {
        const text = await fetch(`${origin}/py/${rel}`).then((r) => {
          if (!r.ok) throw new Error(`${rel}: ${r.status}`);
          return r.text();
        });
        pyodide!.FS.writeFile(`/sim/${rel}`, text);
      }),
    );

    progress(90, "Warming up simulation", downloading);
    pyodide.runPython(`
import sys
if "/sim" not in sys.path:
    sys.path.insert(0, "/sim")
`);
    pyodide.runPython(workerSessionCode);

    initFn = pyodide.globals.get("init_session") as (replay: string | null) => string;
    cmdFn = pyodide.globals.get("handle_command") as (raw: string) => string;
    stepFn = pyodide.globals.get("step_one") as () => string;
    statusFn = pyodide.globals.get("session_status") as () => string;

    const params = new URLSearchParams(search);
    const replay = params.get("replay");
    const messages = JSON.parse(initFn(replay ?? ""));
    self.postMessage({ type: "batch", messages });
  } catch (err) {
    self.postMessage({
      type: "fatal",
      message: err instanceof Error ? err.message : String(err),
    });
  }
}

function setBehind(value: boolean, speed: number) {
  if (value !== isBehind) {
    isBehind = value;
    self.postMessage({ type: "behind", behind: value, speed });
  }
}

function scheduleNext() {
  if (timer) {
    clearTimeout(timer);
    timer = 0;
  }
  if (!statusFn) return;
  const st = JSON.parse(statusFn()) as { mode: string; speed: number; steps_left: number };
  if (st.steps_left > 0) {
    timer = self.setTimeout(runTick, 0);
    return;
  }
  if (st.mode !== "running") {
    slowStreak = 0;
    setBehind(false, st.speed);
    return;
  }
  const delay = Math.max(0, nextTickAt - performance.now());
  timer = self.setTimeout(runTick, delay);
}

function runTick() {
  timer = 0;
  if (!stepFn || !statusFn) return;
  const pre = JSON.parse(statusFn()) as { mode: string; speed: number; steps_left: number };
  const wasStepping = pre.steps_left > 0;
  const t0 = performance.now();
  const messages = JSON.parse(stepFn());
  const elapsed = performance.now() - t0;
  self.postMessage({ type: "batch", messages });

  const post = JSON.parse(statusFn()) as { mode: string; speed: number; steps_left: number };
  if (!wasStepping && post.mode === "running") {
    const interval = 1000 / post.speed;
    const lag = performance.now() - (nextTickAt + interval);
    if (elapsed > interval * 1.15 || lag > MAX_LAG_MS * 0.5) {
      slowStreak += 1;
      if (slowStreak >= 2) setBehind(true, post.speed);
    } else {
      slowStreak = 0;
      setBehind(false, post.speed);
    }
    nextTickAt = Math.max(nextTickAt + interval, performance.now() - MAX_LAG_MS);
  } else {
    slowStreak = 0;
    setBehind(false, post.speed);
  }
  scheduleNext();
}

self.onmessage = (event: MessageEvent) => {
  const data = event.data;
  if (data?.type === "init") {
    void boot(String(data.search ?? ""));
    return;
  }
  if (data?.type === "command" && cmdFn && statusFn) {
    const raw = String(data.raw);
    const messages = JSON.parse(cmdFn(raw));
    self.postMessage({ type: "batch", messages });

    const cmd = JSON.parse(raw) as { type: string };
    if (cmd.type === "play" || cmd.type === "set_speed" || cmd.type === "reset") {
      nextTickAt = performance.now();
      slowStreak = 0;
      const st = JSON.parse(statusFn()) as { speed: number };
      setBehind(false, st.speed);
    }
    scheduleNext();
  }
};
