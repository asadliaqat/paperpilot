# PaperPilot research worker

The serial worker implementation is `webapp/backend/app/worker.py`. Run exactly one worker process for the MVP because the research pipeline still uses module-level session state.

Start it from PowerShell with:

```powershell
cd D:\research-paper-agent\webapp\backend
..\..\.venv\Scripts\python.exe -m app.worker
```

The API stores queued work in MongoDB. The worker claims jobs, persists stage progress, pauses at the existing limited-evidence gate, and writes DOCX files to a private backend directory. It retries MongoDB connectivity when Atlas is unavailable and does not report jobs as complete without a paper result.
