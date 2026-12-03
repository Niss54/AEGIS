# Deploying AEGIS-CLIMATE Backend on Render

AEGIS-CLIMATE includes a ready-to-use Render Blueprint ([`render.yaml`](../render.yaml)) and Python runtime pin ([`.python-version`](../.python-version)) for deploying the FastAPI backend (`backend/run.py`) alongside the Vercel frontend (`https://aegis-eight-delta.vercel.app`).

---

## Option 1: One-Click Blueprint Deploy (Recommended)

1. Sign in to [Render](https://dashboard.render.com/) and click **New + -> Blueprint**.
2. Connect the GitHub repository `Niss54/AEGIS` (branch `main`).
3. Render automatically reads `render.yaml` and configures:
   - **Service:** `aegis-climate-api` (`runtime: python`, Python `3.12.7`)
   - **Build Command:** `pip install --upgrade pip && pip install -r requirements.txt`
   - **Start Command:** `python backend/run.py`
   - **Health Check Path:** `/health`
4. Optionally provide any external keys (`GEMINI_API_KEY`, `GROQ_API_KEY`, `MAPBOX_API_TOKEN`, `ELEVENLABS_API_KEY`, `OPENMETEO_API_KEY`) when prompted, or leave them blank to use deterministic local fallbacks.
5. Click **Apply** and wait for the deploy to reach `Live`.

---

## Option 2: Manual Web Service Setup

If creating a Web Service manually in Render:
- **Language / Runtime:** `Python 3` (pinned to `3.12.7` via `.python-version`)
- **Build Command:** `pip install --upgrade pip && pip install -r requirements.txt`
- **Start Command:** `python backend/run.py`
- **Health Check Path:** `/health`
- **Environment Variables:**
  - `ENVIRONMENT=production`
  - `DEBUG=false`
  - `PYTHONUNBUFFERED=1`
  - `PYTHONPATH=.`
  - `ALLOWED_ORIGINS=["https://aegis-eight-delta.vercel.app","http://localhost:5173"]`

---

## Connect Your New Render URL to Vercel

Once Render assigns your live URL (e.g. `https://aegis-climate-api.onrender.com`):

1. Verify `https://<your-render-url>/health` returns `{"status":"operational",...}`.
2. You can immediately test it on `https://aegis-eight-delta.vercel.app` using the **Backend Endpoint Override** field in the Command Radar panel.
3. Update the backend target URL in:
   - `vercel.json`
   - `frontend/vercel.json`
   - `frontend/src/App.tsx`
   and push to `main` so Vercel rewrites `/api/v1/*`, `/api/v2/*`, and `/mcp/*` directly to Render.
