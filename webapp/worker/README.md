# PaperPilot research worker

The serial worker implementation is `webapp/backend/app/worker.py`. Run exactly one worker process for the MVP because the research pipeline still uses module-level session state.

Start it from PowerShell with:

```powershell
cd D:\research-paper-agent\webapp\backend
..\..\.venv\Scripts\python.exe -m app.worker
```

The API stores queued work in MongoDB. The worker claims jobs, persists stage progress, pauses at the existing limited-evidence gate, and writes DOCX files to a private backend directory. It retries MongoDB connectivity when Atlas is unavailable and does not report jobs as complete without a paper result.

## Railway worker service

Create a separate Railway service from the same GitHub repository and branch as the API. Keep this service's **Root Directory** at `/` (the repository root): the worker imports shared `modules/` and `config.py`, which are outside `webapp/backend`.

Configure the worker service:

- **Build Command:** `pip install -r railway-worker-requirements.txt`
- **Start Command:** `python run_paperpilot_worker.py`
- **Healthcheck Path:** leave blank; this worker does not serve HTTP.
- **Public Networking / Domain:** not needed.
- **Replicas:** one only; the research pipeline uses process-level session state.

Add these service variables, using Railway references to the backend service when available:

- `MONGODB_URI` — reference the backend's existing MongoDB URI.
- `MONGODB_DATABASE` — use the same database name as the backend (defaults to `paperpilot`).
- `GROQ_API_KEY` — reference the backend's existing Groq key.
- `S2_API_KEY` — optional; reference it if configured on the backend.
- `CONTACT_EMAIL` — optional; reference it if configured on the backend.

For a Railway reference variable, select the value from the autocomplete list or use the form `${{paperpilot-backend.MONGODB_URI}}`, replacing `paperpilot-backend` with the exact backend service name. Never paste secrets into this file or commit them.

The entry point exits with a clear error if `MONGODB_URI` or `GROQ_API_KEY` is missing. After deployment, check the worker's deployment logs for `PaperPilot worker connected to MongoDB; polling research and conversation jobs.` Then create one small research job and confirm its status moves from `queued` to `running` and then to a completed or reviewable draft.

Railway Free currently allows three services per project and includes $5 in monthly usage credits, but free services sleep when idle. A background worker may not be woken by an HTTP request, so this setup is suitable for trying the worker but does not guarantee that it will process jobs immediately or stay available at no cost. Check Railway usage and verify the worker stays active while a job is queued.
