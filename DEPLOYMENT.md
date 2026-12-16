# CRDF - Deployment Guide

CRDF (Claim Research and Detection Framework) can be deployed either as a single Docker web service on **Render** (using `Dockerfile` + `render.yaml`) or as a two-container stack locally with **Docker Compose** (`docker-compose.yml`).

---

## Option 1: Deploy to Render (Click-by-Click)

1. **Push your branch to GitHub**
   - Ensure `Dockerfile`, `render.yaml`, `requirements.txt`, `web_app.py`, and `src/` are pushed to your GitHub repository.
   - Verify `.env` is **not** committed (`.gitignore` excludes it).

2. **Connect your GitHub repository in Render**
   - Sign in to [Render](https://dashboard.render.com/).
   - Click **New +** -> **Blueprint** (or **Web Service** if configuring manually).
   - Connect your GitHub account if not already connected, and select the `crdf` repository and branch (`deploy-ready` or your target deploy branch).
   - Render reads `render.yaml`, which configures:
     - **Runtime:** Docker (`./Dockerfile`)
     - **Health check path:** `/api/health`
     - **Port:** Render automatically injects `PORT`, and the container binds to `0.0.0.0:$PORT` with a `620s` keep-alive timeout.

3. **Set required environment variables**
   In the Render Blueprint / Service **Environment** page, fill in the variables listed in `render.yaml` (`sync: false`):
   - `GEMINI_API_KEY`: Your Google Gemini API key (required)
   - `SERPER_API_KEY`: Your Serper.dev API key (required for web search)
   - `ACCESS_CODE`: A secret access code to protect your public URL (recommended)
   - `ALLOWED_ORIGINS`: Your Render service URL, e.g. `https://crdf-web.onrender.com` (comma-separated if multiple; never `*`)
   - `MODEL`: Optional model override (e.g. `gemini/gemini-3.5-flash-lite`)
   - `PIPELINE_TIMEOUT_SECONDS`: `600`
   - `RATE_LIMIT_PER_HOUR`: `5` (per-IP hourly limit on `/api/analyze`)
   - `MAX_UPLOAD_MB`: `10` (per-file upload cap)

4. **Deploy**
   - Click **Apply** / **Create Web Service**.
   - Render builds the multi-stage Docker image (Node 20 builds `dist/`, Python 3.12 installs dependencies and serves both the UI and `/api/*`).
   - Wait for the deploy status to turn **Live** and the `/api/health` check to return `200 OK`.

5. **Test the live deployment**
   - Health check: open `https://<your-service>.onrender.com/api/health` and confirm `"status": "ok"` and `"ready": true`.
   - Open `https://<your-service>.onrender.com/` in your browser.
   - If `ACCESS_CODE` is set, enter it in the **Access code required** banner and click **Unlock**.
   - Submit a short claim (e.g. `"The Eiffel Tower is in Paris"`) and verify a real determination and PDF download work.

6. **Free-tier sleep & resource behaviour**
   - Render's **Free** web service plan spins down after **15 minutes of inactivity**. The first request after sleep has a cold start of roughly **30–60 seconds** while the container boots.
   - Render's Free plan provides **512 MB RAM**. Heavy multi-agent CrewAI + Matplotlib PDF runs can approach 512 MB; if you observe out-of-memory restarts under concurrent load, upgrade to a Starter/Standard instance (1–2 GB RAM).
   - Render's HTTP request timeout must accommodate long analyses; `uvicorn` and `PIPELINE_TIMEOUT_SECONDS` are configured for `600s`.

---

## Option 2: Local Docker Compose (Frontend Nginx :80 + Backend FastAPI :8000)

1. Copy `.env.example` to `.env` and fill in `GEMINI_API_KEY`, `SERPER_API_KEY`, and optionally `ACCESS_CODE`:
   ```bash
   cp .env.example .env
   ```
2. Build and start both containers:
   ```bash
   docker compose build
   docker compose up -d
   ```
3. Verify:
   - Health check via Nginx proxy: `curl http://localhost/api/health`
   - Open `http://localhost` in your browser.
4. Stop containers when finished:
   ```bash
   docker compose down
   ```

---

## Environment Variables Reference

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `GEMINI_API_KEY` | Yes | — | Google Gemini API key |
| `SERPER_API_KEY` | Yes | — | Serper web search API key |
| `ACCESS_CODE` | Recommended | `""` | Shared access code required in `X-Access-Code` header |
| `ALLOWED_ORIGINS` | Recommended | `""` | Comma-separated allowed CORS origins (wildcard `*` rejected) |
| `RATE_LIMIT_PER_HOUR` | No | `5` | Max `/api/analyze` requests per IP per hour (`0` disables) |
| `MAX_UPLOAD_MB` | No | `10` | Max upload size per file in MB |
| `PIPELINE_TIMEOUT_SECONDS` | No | `600` | Backend pipeline timeout in seconds |
| `MODEL` | No | `gemini/gemini-3.5-flash-lite` | LLM model identifier |
| `PORT` | Render sets | `8000` | Port bound by `uvicorn` on `0.0.0.0` |
| `VITE_API_URL` | Build-time | `/api` | Frontend API base URL |
