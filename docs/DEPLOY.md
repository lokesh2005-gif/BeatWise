# Deploying BeatWise (Free One-Click on Render)

1. Push this repository to GitHub.
2. In Render, click **New -> Blueprint** and connect the repository (`render.yaml` is detected automatically).
3. Render builds `data/processed/app.db` from `data/raw/`, seeds demo visits, and starts `uvicorn` on `$PORT`.
4. Health check: `/api/health`.

**Persistence caveat:** On Render's free tier, the filesystem is ephemeral. New visits logged during a live demo persist while the instance is running, and reset to the seeded baseline on redeploy or spin-down. For production, attach a persistent disk or switch to managed Postgres.
