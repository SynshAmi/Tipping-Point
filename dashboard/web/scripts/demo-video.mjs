// Records the ~45 s demo video of the site, frame by frame.
//
// Needs a production preview that is already open:
//   npm --prefix dashboard/web run build ; npx --prefix dashboard/web vite preview
// Then, from dashboard/web:
//   node scripts/demo-video.mjs              capture, build the frames, then encode
//   node scripts/demo-video.mjs --no-encode  capture and build the frames only, to check them
//   node scripts/demo-video.mjs --encode     encode the frames already built
// FFMPEG=path/to/ffmpeg if ffmpeg is not on PATH; BASE_URL to use another server.
//
// The Lab runs in paused step mode: one screenshot per simulated second (or a few,
// once nothing new happens), each one repeated so every scene lasts its target
// length. Page scrolls take one screenshot per frame. Nothing in the site changes.
// Each caption is drawn on the page once and saved on its own, then laid over its
// scene by ffmpeg, so it can fade in and out at the cuts while the page stays still.

import { execFileSync } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, readdirSync, rmSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "@playwright/test";

const BASE_URL = process.env.BASE_URL ?? "http://localhost:4173";
const FFMPEG = process.env.FFMPEG ?? "ffmpeg";
const OUT = "demo-out";
const STILLS = join(OUT, "stills");
const CAPTIONS = join(OUT, "captions");
const RAW = join(OUT, "raw");
const FRAMES = join(OUT, "frames");
const VIDEO = join(OUT, "tipping-point-demo.mp4");
const FPS = 30;
const SEED = 42;
/** The same burst in both Lab runs: capacity left, and seconds. */
const BURST = { fraction: 0.1, duration: 15 };
const THEME = "dark";
const SITE = "tipping-point-metastable.pages.dev";
/** No run in this video needs more simulated seconds than this per scene. */
const MAX_STEPS = 600;
/** One caption box for every scene: bottom centre, below the Lab's playback controls. */
const CAPTION = { bottom: 40, width: 880, height: 52 };
const FADE = 0.3;

/** Seconds of video per scene. */
const LENGTHS = { hero: 2, stuck: 10, budget: 7, groq: 8, findings: 6, "use-it": 6, end: 3 };

/** Each scene: its name and its stills. */
const scenes = [];

const args = process.argv.slice(2);
if (!args.includes("--encode")) {
  await capture();
  buildFrames();
}
if (!args.includes("--no-encode")) encode();

async function capture() {
  rmSync(OUT, { recursive: true, force: true });
  mkdirSync(STILLS, { recursive: true });
  mkdirSync(CAPTIONS, { recursive: true });

  const browser = await chromium.launch();
  const page = await browser.newPage({
    viewport: { width: 1920, height: 1080 },
    deviceScaleFactor: 1,
    reducedMotion: "reduce",
  });
  await page.addInitScript((theme) => localStorage.setItem("theme", theme), THEME);
  page.setDefaultTimeout(180_000);

  try {
    await page.goto(`${BASE_URL}/`);
    await page.locator(".main-button").waitFor();
    await setUpLab(page, "openai-documented");

    await scene(page, "hero", "ai agents retrying a rate limited llm api", async (shot) => {
      await shot();
    });

    await scene(page, "stuck", `a ${BURST.duration} second burst. retries keep it stuck`, async (shot) => {
      await enterStepMode(page);
      await steps(page, shot, 10);
      await page.locator("button.inject").click();
      await stepUntil(page, shot, async () => (await status(page)) === "stuck");
      // Then faster, until goodput is down at its floor.
      await stepUntil(page, shot, async () => (await percentOfNormal(page)) < 10, 5);
      await shot(10);
    });

    await scene(page, "budget", "a shared retry budget pulls it back", async (shot) => {
      await page.locator("#policy").selectOption("retry_budget");
      await stepUntil(page, shot, async () => (await status(page)) === "healthy");
      await steps(page, shot, 6);
    });

    await setUpLab(page, "groq-measured");
    await scene(page, "groq", "on groq, rejected requests dont count. it recovers on its own", async (shot) => {
      await enterStepMode(page);
      await steps(page, shot, 10);
      await page.locator("button.inject").click();
      // It stays healthy: show the burst and the dip and climb after it.
      await steps(page, shot, BURST.duration + 40);
    });

    await page.goto(`${BASE_URL}/findings`);
    await scene(page, "findings", "it gets stuck most when rejected requests still count against your limit", async (shot) => {
      await scrollTo(page, shot, "#finding-05", 1 / 6, LENGTHS.findings);
    });

    await page.goto(`${BASE_URL}/use-it`);
    await scene(page, "use-it", "test your own provider and app", async (shot) => {
      // A steady scroll from the top until the last chaos terminal is in view.
      await page.evaluate(() => document.fonts.ready);
      const last = page.locator(".cli-steps").nth(1).locator(".cli-term").last();
      const to = await last.evaluate((el) => el.getBoundingClientRect().bottom + window.scrollY + 40 - window.innerHeight);
      await scroll(page, shot, 0, to, LENGTHS["use-it"], false);
    });

    await scene(page, "end", null, async (shot) => {
      await endCard(page);
      await shot();
    });
  } finally {
    await browser.close();
  }

  for (const { name, stills } of scenes) console.log(`${name}: ${stills.length} stills`);
}

/** A new run at 00:00 with the provider, SDK default, the seed and the burst. */
async function setUpLab(page, provider) {
  // Before the reset, so the new run has no policy change on its chart.
  const policy = page.locator("#policy");
  if ((await policy.inputValue()) !== "sdk_default") await policy.selectOption("sdk_default");
  await page.locator("button", { hasText: "Setup" }).click();
  const dialog = page.locator("dialog.setup");
  await dialog.getByLabel("Provider").selectOption(provider);
  const slider = (name) => dialog.locator(".slider", { hasText: name }).locator("input");
  await slider("Capacity left").fill(String(Math.round(BURST.fraction * 100)));
  await slider("Duration").fill(String(BURST.duration));
  await dialog.locator("#seed").fill(String(SEED));
  await dialog.locator("button", { hasText: "Reset run" }).click();
  await page.locator(".elapsed", { hasText: "00:00 /" }).waitFor();
  await page.evaluate(() => document.fonts.ready);
}

/** Stepping works once paused: Start, and pause at once. */
async function enterStepMode(page) {
  const main = page.locator(".main-button");
  await main.click();
  await page.locator(".main-button", { hasText: "Pause" }).waitFor();
  await main.click();
  await page.locator(".main-button", { hasText: "Resume" }).waitFor();
}

/** Runs one scene; `shot(n)` records the page as it is now, for n frames' worth of stills. */
async function scene(page, name, caption, body) {
  const stills = [];
  if (caption) await saveCaption(page, name, caption);
  await body(async (times = 1) => {
    const file = join(STILLS, `${name}-${String(stills.length).padStart(4, "0")}.png`);
    await page.screenshot({ path: file });
    for (let i = 0; i < times; i++) stills.push(file);
  });
  scenes.push({ name, stills });
}

async function status(page) {
  return page.locator('.hero .status [data-shown="true"]').getAttribute("data-word");
}

async function percentOfNormal(page) {
  const readout = await page.locator(".hero .readout").first().textContent();
  return Number(readout.match(/(\d+)% of normal/)[1]);
}

/** Steps one simulated second with the arrow key, and waits until the clock shows it. */
async function step(page) {
  const before = await page.locator(".elapsed").textContent();
  // No hover state and no focused control in the picture.
  await page.mouse.move(0, 0);
  await page.evaluate(() => document.activeElement?.blur());
  await page.keyboard.press("ArrowRight");
  await page.waitForFunction(
    (text) => document.querySelector(".elapsed")?.textContent !== text,
    before,
  );
}

async function steps(page, shot, count) {
  for (let i = 0; i < count; i++) {
    await step(page);
    await shot();
  }
}

/** Steps `stride` simulated seconds per still until `done()`. */
async function stepUntil(page, shot, done, stride = 1) {
  for (let i = 0; i < MAX_STEPS; i += stride) {
    for (let j = 0; j < stride; j++) await step(page);
    await shot();
    if (await done()) return;
  }
  throw new Error(`Not reached in ${MAX_STEPS} simulated seconds`);
}

/** Scrolls from the top until the element is `at` (a share of the screen height) from the top. */
async function scrollTo(page, shot, selector, at, seconds) {
  await page.evaluate(() => document.fonts.ready);
  const target = await page
    .locator(selector)
    .evaluate((el, at) => el.getBoundingClientRect().top + window.scrollY - window.innerHeight * at, at);
  await scroll(page, shot, 0, target, seconds);
}

/** Scrolls from one position to another, one still per frame: eased, or at a steady speed. */
async function scroll(page, shot, from, to, seconds, eased = true) {
  const frames = seconds * FPS;
  for (let i = 0; i < frames; i++) {
    const t = i / (frames - 1);
    const share = eased ? (t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2) : t;
    await page.evaluate((y) => window.scrollTo({ top: y, behavior: "instant" }), from + (to - from) * share);
    await shot();
  }
}

/** Draws the caption bar in the site's fonts and colours, saves it as captions/<scene>.png, and removes it. */
async function saveCaption(page, name, text) {
  const bar = await page.evaluate(
    ({ text, box }) => {
      const bar = document.createElement("div");
      bar.id = "demo-caption";
      bar.textContent = text;
      Object.assign(bar.style, {
        position: "fixed",
        bottom: `${box.bottom}px`,
        left: "50%",
        width: `${box.width}px`,
        height: `${box.height}px`,
        transform: "translateX(-50%)",
        zIndex: "1000",
        background: "var(--accent)",
        color: "var(--on-accent)",
        font: `600 28px/${box.height}px var(--font-body)`,
        textAlign: "center",
        whiteSpace: "nowrap",
        overflow: "hidden",
      });
      document.body.append(bar);
      return document.fonts.ready.then(() => ({ fits: bar.scrollWidth <= bar.clientWidth }));
    },
    { text, box: CAPTION },
  );
  if (!bar.fits) throw new Error(`Caption too long for ${CAPTION.width}px: ${text}`);
  await page.locator("#demo-caption").screenshot({ path: join(CAPTIONS, `${name}.png`) });
  await page.evaluate(() => document.getElementById("demo-caption").remove());
}

/** The site's own header brand (logo and wordmark), scaled up, with the address below. */
async function endCard(page) {
  await page.evaluate((site) => {
    const card = document.createElement("div");
    Object.assign(card.style, {
      position: "fixed",
      inset: "0",
      zIndex: "1001",
      display: "flex",
      flexDirection: "column",
      alignItems: "center",
      justifyContent: "center",
      gap: "160px",
      background: "var(--bg)",
      color: "var(--ink)",
    });
    // Inside a .nav, so the header's own styles apply to the copy.
    const nav = document.createElement("div");
    nav.className = "nav";
    Object.assign(nav.style, { border: "0", background: "none", transform: "scale(4)" });
    nav.append(document.querySelector(".nav-brand").cloneNode(true));
    const url = document.createElement("p");
    url.textContent = site;
    Object.assign(url.style, { margin: "0", font: "400 40px/1 var(--font-body)" });
    card.append(nav, url);
    document.body.append(card);
  }, SITE);
  await page.evaluate(() => document.fonts.ready);
}

/**
 * Repeats each still for its share of the scene, then lays each scene's caption
 * over it, fading in after the cut before it and out before the cut after it.
 * The finished frames stay in demo-out/frames, to check before encoding.
 */
function buildFrames() {
  for (const dir of [RAW, FRAMES]) {
    rmSync(dir, { recursive: true, force: true });
    mkdirSync(dir, { recursive: true });
  }
  const inputs = ["-framerate", String(FPS), "-i", join(RAW, "%05d.png")];
  const filters = [];
  let frame = 0;
  let last = "0:v";
  for (const { name, stills } of scenes) {
    const total = LENGTHS[name] * FPS;
    const start = frame / FPS;
    for (let i = 0; i < total; i++) {
      const still = stills[Math.floor((i * stills.length) / total)];
      copyFileSync(still, join(RAW, `${String(frame++).padStart(5, "0")}.png`));
    }
    const caption = join(CAPTIONS, `${name}.png`);
    if (!existsSync(caption)) continue;
    const end = frame / FPS;
    const n = inputs.filter((arg) => arg === "-i").length;
    inputs.push("-loop", "1", "-framerate", String(FPS), "-i", caption);
    // The first scene starts with its caption already there.
    const fadeIn = start > 0 ? `fade=t=in:st=${start}:d=${FADE}:alpha=1,` : "";
    filters.push(
      `[${n}:v]format=rgba,${fadeIn}fade=t=out:st=${end - FADE}:d=${FADE}:alpha=1[c${n}]`,
      `[${last}][c${n}]overlay=x=(W-w)/2:y=H-h-${CAPTION.bottom}:shortest=1[v${n}]`,
    );
    last = `v${n}`;
  }
  execFileSync(FFMPEG, [
    "-y", "-loglevel", "error", ...inputs,
    "-filter_complex", filters.join(";"),
    "-map", `[${last}]`, "-frames:v", String(frame), "-pix_fmt", "rgb24",
    join(FRAMES, "%05d.png"),
  ], { stdio: "inherit" });
  rmSync(RAW, { recursive: true, force: true });
  console.log(`${FRAMES}: ${frame} frames, ${(frame / FPS).toFixed(1)} s`);
}

/** Encodes the finished frames once. */
function encode() {
  execFileSync(FFMPEG, [
    "-y", "-loglevel", "error",
    "-framerate", String(FPS),
    "-i", join(FRAMES, "%05d.png"),
    "-c:v", "libx264", "-preset", "slow", "-crf", "18",
    "-pix_fmt", "yuv420p", "-movflags", "+faststart",
    VIDEO,
  ], { stdio: "inherit" });
  console.log(`${VIDEO}: ${readdirSync(FRAMES).length} frames`);
}
