# Deploy Tipping Point (Static on Cloudflare Pages)

The site is **100% static** — the Lab runs the Python SimPy simulation directly in the visitor's browser via Pyodide in a Web Worker, and Findings/CLI load from build-time static JSON. No backend server is needed.

## 1. Deploy to Cloudflare Pages
1. Create a free account on [Cloudflare](https://dash.cloudflare.com) and connect your GitHub repository.
2. Go to **Workers & Pages → Create → Pages → Connect to Git** and select `Tipping-Point`.
3. Set:
   - **Production branch:** `main`
   - **Root directory:** `dashboard/web`
   - **Build command:** `npm run build` (runs `sync-engine.mjs` + `tsc && vite build`)
   - **Build output directory:** `dist`
4. No environment variables are required (`VITE_API_URL` is no longer used).
5. Click **Save and Deploy**. SPA routing (`/findings`, `/how-it-works`, `/cli`) is handled by `dashboard/web/public/_redirects`.

## 2. Verify
1. Open your Pages URL (`https://<project>.pages.dev`).
2. Visit `/findings`, `/how-it-works`, and `/cli` (load instantly from static assets).
3. On `/` (Lab), wait for the one-time Pyodide engine download (~10 MB, cached by the browser), then run `Start` → `Inject burst` → `STUCK.` → switch to `Retry budget` → `HEALTHY.`.

## 3. Retire Render & UptimeRobot (if previously set up)
- **Render:** Open your Render dashboard → select `tipping-point-api` → **Settings → Delete Web Service** (no backend is needed anymore).
- **UptimeRobot:** Open your UptimeRobot dashboard → delete the `/health` monitor.
