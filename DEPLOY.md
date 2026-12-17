# Deploy Tipping Point (Render + Cloudflare Pages)

Target architecture: static React frontend on **Cloudflare Pages** (free) + FastAPI/WebSocket backend on **Render** (free tier).

## 1. Accounts & GitHub
1. Create free accounts on [Render](https://render.com) and [Cloudflare](https://dash.cloudflare.com).
2. Connect your GitHub account and grant access to this repository.

## 2. Deploy the Backend First (Render)
1. In Render, click **New → Blueprint** (or **New → Web Service**), select this repo, and let it read `render.yaml`.
2. Leave `ALLOWED_ORIGIN` blank for now and click **Apply / Create Web Service**.
3. Wait for the build (`pip install -e .`) and copy your Render URL (e.g. `https://tipping-point-api.onrender.com`).
4. Verify: open `https://tipping-point-api.onrender.com/health` — it returns `{"status":"ok"}`.

## 3. Deploy the Frontend (Cloudflare Pages)
1. In Cloudflare Dashboard, go to **Workers & Pages → Create → Pages → Connect to Git** and pick this repo.
2. Set:
   - **Root directory:** `dashboard/web`
   - **Build command:** `npm run build`
   - **Build output directory:** `dist`
3. Under **Environment variables (Production)**, add:
   - `VITE_API_URL` = `https://tipping-point-api.onrender.com` (your Render URL, no trailing slash).
4. Click **Save and Deploy**. Copy your Pages URL (e.g. `https://tipping-point.pages.dev`).
5. SPA routing (`/findings`, `/how-it-works`, `/cli`) is handled automatically by `dashboard/web/public/_redirects`.

## 4. Connect CORS & Verify
1. Back in Render → **Environment**, set `ALLOWED_ORIGIN` = `https://tipping-point.pages.dev` and save (Render redeploys).
2. Open your Pages URL, visit `/findings`, `/how-it-works`, `/cli` (all load from static JSON even while Render sleeps), and run the Lab demo (`Start` → `Inject burst` → `STUCK.` → switch to `Retry budget` → `HEALTHY.`).

## 5. Keep-Warm Monitor & Free-Hour Limit
- Render's free tier provides **750 free instance hours/month** per workspace and spins down after **15 minutes** of inactivity (~1 min cold start; the Lab shows *"Waking up the lab, this can take up to a minute"* while retrying).
- To avoid cold starts during demos, create a free [UptimeRobot](https://uptimerobot.com) HTTP monitor pinging `https://tipping-point-api.onrender.com/health` every **5 minutes**. Note that keeping one service awake 24/7 uses ~720–744 of your 750 monthly free hours.
