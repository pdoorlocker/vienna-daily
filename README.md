# Vienna & Austria Daily Briefing

A single permanent, calm, expat-friendly GitHub Pages site powered by a daily-refreshed Google Doc.

## How it works

1. **Daily refresh (~8:00 AM Vienna time):** Gemini updates the permanent Google Doc using public web sources only (no personal info).
2. **Rebuild & deploy:** `.github/workflows/update.yml` runs `scripts/build.py` to fetch the published Google Doc HTML, strip Google's inline styling, and publish a clean mobile-friendly `index.html` via GitHub Pages.

## One-time setup

1. **Publish the Google Doc to the web**
   - Open your *Vienna Daily Briefing* Google Doc.
   - Click **File → Share → Publish to web → Publish**.
   - Copy the published link (or use the `export?format=html` URL if publicly viewable).
   - Add it as a GitHub Repository Variable: **Settings → Secrets and variables → Actions → Variables → `DOC_URL`**.

2. **Enable GitHub Pages**
   - Go to **Settings → Pages → Build and deployment → Source** and choose **GitHub Actions**.

3. **Optional (recommended): Trigger reliably with cron-job.org**
   - Create a fine-grained GitHub Personal Access Token scoped **only** to this repository with **Actions: Read and write**.
   - On [cron-job.org](https://cron-job.org), create a daily job at **08:30 Europe/Vienna**:
     - **URL:** `https://api.github.com/repos/<YOUR_USERNAME>/vienna-daily/actions/workflows/update.yml/dispatches`
     - **Method:** `POST`
     - **Headers:**
       - `Accept: application/vnd.github+json`
       - `Authorization: Bearer <YOUR_TOKEN>`
       - `Content-Type: application/json`
     - **Body:** `{"ref":"main"}`
