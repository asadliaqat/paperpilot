# PaperPilot

PaperPilot web app with a React frontend, FastAPI backend, MongoDB persistence, and a research worker. The worker uses the root-level `modules` research pipeline.

## Local development

1. Create `webapp/backend/.env` from `webapp/backend/.env.example` and set `MONGODB_URI`.
2. Install backend dependencies: `pip install -r webapp/backend/requirements.txt -r requirements.txt`.
3. Start the API from `webapp/backend`: `uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`.
4. Start one research worker in another terminal from `webapp/backend`: `python -m app.worker`.
5. Start the frontend from `webapp/frontend`: `npm install` then `npm run dev`.

Open the Vite URL, normally `http://localhost:5173`.

## Hosting

See `webapp/DEPLOYMENT.md` for the GitHub, Vercel, Render, and MongoDB Atlas setup. The root `render.yaml` configures the API service. The worker must also be deployed as a separate background service for research generation; run `python -m app.worker` with root directory `webapp/backend` and the same MongoDB environment variables.

Never commit `.env` files, database credentials, API keys, virtual environments, or generated research artifacts.
