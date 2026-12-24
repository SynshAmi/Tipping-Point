// Records the ~45 s demo video of the site, frame by frame.
//
// Needs a production preview that is already open:
//   npm --prefix dashboard/web run build ; npx --prefix dashboard/web vite preview
// Then, from dashboard/web:
//   node scripts/demo-video.mjs              capture stills, then encode
//   node scripts/demo-video.mjs --no-encode  capture stills only, to check them
//   node scripts/demo-video.mjs --encode     encode the stills already captured
// FFMPEG=path/to/ffmpeg if ffmpeg is not on PATH; BASE_URL to use another server.
//
// The Lab runs in paused step mode: one screenshot per simulated second (or a few,
// once nothing new happens), each one repeated so every scene lasts its target
// length. Page scrolls take one screenshot per frame. Nothing in the site changes: captions are added to the page from here.

import { execFileSync } from "node:child_process";
import { copyFileSync, mkdirSync, readdirSync, rmSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "@playwright/test";

const BASE_URL = process.env.BASE_URL ?? "http://localhost:4173";
const FFMPEG = process.env.FFMPEG ?? "ffmpeg";
const OUT = "demo-out";
const STILLS = join(OUT, "stills");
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

/** Seconds of video per scene. */
const LENGTHS = { hero: 2, stuck: 10, budget: 7, groq: 8, findings: 6, "use-it": 6, end: 3 };

/** Each scene: its name and its stills. */
const scenes = [];

const args = process.argv.slice(2);
if (!args.includes("--encode")) await capture();
if (!args.includes("--no-encode")) encode();

async function capture() {
  rmSync(OUT, { recursive: true, force: true });
  mkdirSync(STILLS, { recursive: true });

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
    await scene(page, "groq", "on groq, rejected requests dont count. it dips, then recovers on its own", async (shot) => {
      await enterStepMode(page);
      await steps(page, shot, 10);
      await page.locator("button.inject").click();
      // It stays healthy: show the burst and the dip and climb after it.
      await steps(page, shot, BURST.duration + 40);
    });

    await page.goto(`${BASE_URL}/findings`);
    await scene(page, "findings", "it only gets stuck if rejected requests still count against your limit", async (shot) => {
      await scrollTo(page, shot, "#finding-05", 1 / 6, LENGTHS.findings);
    });

    await page.goto(`${BASE_URL}/use-it`);
    // The terminals fill the column, so the page stops with the caption in a gap
    // between two of them, and moves on without it.
    const useIt = "test your own provider and app";
    await scene(page, "use-it", useIt, async (shot) => {
      const steps = page.locator(".cli-steps");
      const probe = await captionUnder(page, steps.nth(0).locator(".cli-term").last());
      const chaos = await captionUnder(page, steps.nth(1).locator(".cli-term").last());
      await page.evaluate((y) => window.scrollTo({ top: y, behavior: "instant" }), probe);
      await shot(2.5 * FPS);
      await setCaption(page, null);
      await scroll(page, shot, probe, chaos, 1.5);
      await setCaption(page, useIt);
      await shot(2 * FPS);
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
  await setCaption(page, caption);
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

/** Scrolls from one position to another, eased, one still per frame. */
async function scroll(page, shot, from, to, seconds) {
  const frames = seconds * FPS;
  for (let i = 0; i < frames; i++) {
    const t = i / (frames - 1);
    const eased = t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2;
    await page.evaluate((y) => window.scrollTo({ top: y, behavior: "instant" }), from + (to - from) * eased);
    await shot();
  }
}

/** The scroll position that puts the (visible) caption just under the element. */
async function captionUnder(page, element) {
  await page.evaluate(() => document.fonts.ready);
  const captionTop = await page.locator("#demo-caption").evaluate((bar) => bar.getBoundingClientRect().top);
  const bottom = await element.evaluate((el) => el.getBoundingClientRect().bottom + window.scrollY);
  return bottom + 16 - captionTop;
}

/** A bar at the bottom centre, in the site's fonts and colours; null hides it. */
async function setCaption(page, text) {
  await page.evaluate((text) => {
    let bar = document.getElementById("demo-caption");
    if (!bar) {
      bar = document.createElement("div");
      bar.id = "demo-caption";
      Object.assign(bar.style, {
        position: "fixed",
        left: "50%",
        bottom: "56px",
        transform: "translateX(-50%)",
        zIndex: "1000",
        padding: "14px 28px",
        background: "var(--accent)",
        color: "var(--on-accent)",
        font: "600 34px/1.2 var(--font-body)",
        whiteSpace: "nowrap",
      });
      document.body.append(bar);
    }
    bar.textContent = text ?? "";
    bar.style.display = text ? "block" : "none";
  }, text);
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

/** Repeats each still for its share of the scene, then encodes once. */
function encode() {
  if (scenes.length === 0) loadScenes();
  rmSync(FRAMES, { recursive: true, force: true });
  mkdirSync(FRAMES, { recursive: true });
  let frame = 0;
  for (const { name, stills } of scenes) {
    const total = LENGTHS[name] * FPS;
    for (let i = 0; i < total; i++) {
      const still = stills[Math.floor((i * stills.length) / total)];
      copyFileSync(still, join(FRAMES, `${String(frame++).padStart(5, "0")}.png`));
    }
  }
  execFileSync(FFMPEG, [
    "-y", "-loglevel", "error",
    "-framerate", String(FPS),
    "-i", join(FRAMES, "%05d.png"),
    "-c:v", "libx264", "-preset", "slow", "-crf", "18",
    "-pix_fmt", "yuv420p", "-movflags", "+faststart",
    VIDEO,
  ], { stdio: "inherit" });
  rmSync(FRAMES, { recursive: true, force: true });
  console.log(`${VIDEO}: ${frame} frames, ${(frame / FPS).toFixed(1)} s`);
}

/** For --encode: the scenes, rebuilt from the stills on disk. */
function loadScenes() {
  const files = readdirSync(STILLS).sort();
  for (const name of Object.keys(LENGTHS)) {
    const stills = files.filter((f) => f.startsWith(`${name}-`)).map((f) => join(STILLS, f));
    scenes.push({ name, stills });
  }
}
